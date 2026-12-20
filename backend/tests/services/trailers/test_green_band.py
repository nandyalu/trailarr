"""`Remove Green Band`: find the green "approved for all audiences" card at
the start of a trailer and cut it without encoding the video again."""

import random
import shutil
import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import quiv

from services.trailers import video_analysis
from services.trailers.video_analysis import (
    GREEN_BAND_FPS,
    GREEN_BAND_HEIGHT,
    GREEN_BAND_WIDTH,
    get_keyframes,
    get_green_band_end,
    green_band_end_from_frames,
    remove_green_band,
)

GREEN = (0, 110, 50)
BLACK = (0, 0, 0)
SCENE = (120, 90, 70)
WHITE = (240, 240, 240)


def _frame(colour: tuple[int, int, int], text: bool = False) -> bytes:
    """One small RGB frame. With `text`, a white block covers the middle,
    as the words of the card do."""
    w, h = GREEN_BAND_WIDTH, GREEN_BAND_HEIGHT
    out = bytearray()
    for y in range(h):
        for x in range(w):
            in_text = (
                text and h // 3 <= y < 2 * h // 3 and w // 4 <= x < 3 * w // 4
            )
            out += bytes(WHITE if in_text else colour)
    return bytes(out)


def _frames(*parts: tuple[tuple[int, int, int], float, bool]) -> bytes:
    """Frames for (colour, seconds, text) parts, at GREEN_BAND_FPS."""
    raw = b""
    for colour, seconds, text in parts:
        raw += _frame(colour, text) * round(seconds * GREEN_BAND_FPS)
    return raw


def _textured(seconds: float, moving: bool, seed: int = 1) -> bytes:
    """Green with a texture, as grass or leaves are: every pixel is a
    different green. With `moving`, the texture changes in each frame."""
    rng = random.Random(seed)
    w, h = GREEN_BAND_WIDTH, GREEN_BAND_HEIGHT

    def frame() -> bytes:
        out = bytearray()
        for _ in range(w * h):
            g = rng.randint(70, 230)
            out += bytes((rng.randint(0, g // 3), g, rng.randint(0, g // 2)))
        return bytes(out)

    count = round(seconds * GREEN_BAND_FPS)
    if not moving:
        return frame() * count
    return b"".join(frame() for _ in range(count))


def _fade(start, end, seconds: float) -> bytes:
    """Flat frames that change from one colour to another."""
    count = round(seconds * GREEN_BAND_FPS)
    raw = b""
    for i in range(count):
        t = (i + 1) / count
        colour = tuple(round(a + (b - a) * t) for a, b in zip(start, end))
        raw += _frame(colour)
    return raw


def _fade_card(seconds: float, fade_in: bool) -> bytes:
    """The card with its text, fading in from black or out to black."""
    count = round(seconds * GREEN_BAND_FPS)
    card = _frame(GREEN, text=True)
    raw = b""
    for i in range(count):
        t = (i + 1) / count if fade_in else 1 - (i + 1) / count
        raw += bytes(round(v * t) for v in card)
    return raw


class TestGreenBandEndFromFrames:

    def test_the_card_and_the_black_after_it_are_cut(self):
        raw = _frames(
            (BLACK, 0.5, False),
            (GREEN, 4.0, True),
            (BLACK, 0.5, False),
            (SCENE, 10.0, False),
        )
        assert green_band_end_from_frames(raw) == pytest.approx(5.0)

    def test_a_card_at_the_very_start(self):
        raw = _frames((GREEN, 3.0, True), (SCENE, 10.0, False))
        assert green_band_end_from_frames(raw) == pytest.approx(3.0)

    def test_a_trailer_without_the_card_is_kept(self):
        raw = _frames((BLACK, 1.0, False), (SCENE, 10.0, False))
        assert green_band_end_from_frames(raw) is None

    def test_a_short_flash_of_green_is_not_the_card(self):
        raw = _frames((GREEN, 1.0, False), (SCENE, 10.0, False))
        assert green_band_end_from_frames(raw) is None

    def test_green_later_in_the_trailer_is_kept(self):
        raw = _frames((SCENE, 3.0, False), (GREEN, 5.0, False))
        assert green_band_end_from_frames(raw) is None

    def test_a_long_green_opening_is_a_scene_not_the_card(self):
        raw = _frames((GREEN, 16.0, False), (SCENE, 4.0, False))
        assert green_band_end_from_frames(raw) is None

    def test_letterbox_bars_do_not_hide_the_card(self):
        w, h = GREEN_BAND_WIDTH, GREEN_BAND_HEIGHT
        frame = bytearray(_frame(GREEN, text=True))
        for y in list(range(5)) + list(range(h - 5, h)):
            for x in range(w):
                p = (y * w + x) * 3
                frame[p : p + 3] = bytes(BLACK)
        raw = bytes(frame) * (3 * GREEN_BAND_FPS) + _frames(
            (SCENE, 5.0, False)
        )
        assert green_band_end_from_frames(raw) == pytest.approx(3.0)

    def test_no_frames(self):
        assert green_band_end_from_frames(b"") is None

    def test_textured_green_that_moves_is_not_the_card(self):
        raw = _textured(3.0, moving=True) + _frames((SCENE, 5.0, False))
        assert green_band_end_from_frames(raw) is None

    def test_textured_green_that_is_still_is_not_the_card(self):
        raw = _textured(3.0, moving=False) + _frames((SCENE, 5.0, False))
        assert green_band_end_from_frames(raw) is None

    def test_flat_green_that_changes_in_each_frame_is_not_the_card(self):
        # A long, slow change of colour: the green is flat, but no frame
        # is still.
        raw = _fade((0, 60, 20), (40, 250, 90), 2.0)
        raw += _frames((SCENE, 5.0, False))
        assert green_band_end_from_frames(raw) is None

    def test_a_card_that_fades_in_and_out_is_found(self):
        raw = (
            _fade_card(0.5, fade_in=True)
            + _frames((GREEN, 3.0, True))
            + _fade_card(0.5, fade_in=False)
            + _frames((BLACK, 0.5, False), (SCENE, 5.0, False))
        )
        # The end is in the fade-out or the black after it. The cut is at
        # the first keyframe after the end: the start of the scene.
        end = green_band_end_from_frames(raw)
        assert end is not None and 3.5 <= end <= 4.5


class TestGetGreenBandEnd:

    def test_reads_the_frames_from_ffmpeg(self):
        raw = _frames((GREEN, 2.0, True), (SCENE, 5.0, False))
        result = MagicMock(returncode=0, stdout=raw)
        with patch(
            "services.trailers.video_analysis.quiv.run_subprocess",
            return_value=result,
        ) as run:
            assert get_green_band_end("/path/to/t.mkv") == pytest.approx(2.0)
        cmd = run.call_args.args[0]
        assert "-t" in cmd and "rawvideo" in cmd
        # Bytes, not text: the frames are binary.
        assert "text" not in run.call_args.kwargs

    def test_an_ffmpeg_error_keeps_the_video(self):
        result = MagicMock(returncode=1, stdout=b"")
        with patch(
            "services.trailers.video_analysis.quiv.run_subprocess",
            return_value=result,
        ):
            assert get_green_band_end("/path/to/t.mkv") is None

    def test_a_timeout_keeps_the_video(self):
        with patch(
            "services.trailers.video_analysis.quiv.run_subprocess",
            side_effect=subprocess.TimeoutExpired("ffmpeg", 600),
        ):
            assert get_green_band_end("/path/to/t.mkv") is None

    def test_a_job_cancel_propagates(self):
        with patch(
            "services.trailers.video_analysis.quiv.run_subprocess",
            side_effect=quiv.JobCancelledError("stopped"),
        ):
            with pytest.raises(quiv.JobCancelledError):
                get_green_band_end("/path/to/t.mkv")


class TestGetKeyframes:

    def _run(self, stdout: str, seconds: float):
        result = MagicMock(returncode=0, stdout=stdout)
        with patch(
            "services.trailers.video_analysis.quiv.run_subprocess",
            return_value=result,
        ):
            return get_keyframes("/path/to/t.mkv", seconds)

    def test_the_keyframes_at_or_after_the_time(self):
        assert self._run(
            "4.004000,K__\n5.005000,K__\n5.047000,___\n8.008000,K__\n", 5.0
        ) == [
            5.005,
            8.008,
        ]

    def test_a_keyframe_a_little_early_in_the_container_counts(self):
        assert self._run("4.980000,K__\n9.000000,K__\n", 5.0) == [4.98, 9.0]

    def test_only_keyframes_count(self):
        assert self._run("1.000000,K__\n6.000000,___\n", 5.0) == []

    def test_unreadable_lines_are_skipped(self):
        assert self._run("N/A,K__\n\n6.5,K_D\n", 5.0) == [6.5]


class TestRemoveGreenBand:

    @staticmethod
    def _patches(
        tmp_path,
        band=(5.0, None),
        keyframes=(5.0, 7.0),
        durations=(60.0, 55.0),
        cut=None,
    ):
        """The usual mocks: the card ends at 5 s, a keyframe at 5 s, and
        the copy is 5 s shorter with no card."""
        return [
            patch(
                "services.trailers.video_analysis.tempfile.gettempdir",
                return_value=str(tmp_path),
            ),
            patch.object(
                video_analysis, "get_green_band_end", side_effect=list(band)
            ),
            patch.object(
                video_analysis, "get_keyframes", return_value=list(keyframes)
            ),
            patch.object(
                video_analysis, "get_duration", side_effect=list(durations)
            ),
            patch.object(
                video_analysis,
                "cut_start",
                **({"side_effect": cut} if cut else {"return_value": True}),
            ),
        ]

    def _run(self, tmp_path, **kw):
        from contextlib import ExitStack

        with ExitStack() as stack:
            mocks = [
                stack.enter_context(p) for p in self._patches(tmp_path, **kw)
            ]
            result = remove_green_band("/p/1-trailer.mkv")
        return result, mocks[4]

    def test_a_trailer_without_the_card_is_kept(self, tmp_path):
        result, cut = self._run(tmp_path, band=(None,))
        assert result == ("/p/1-trailer.mkv", False)
        cut.assert_not_called()

    def test_no_keyframe_near_the_card_keeps_the_video(self, tmp_path):
        result, cut = self._run(tmp_path, keyframes=(11.0,))
        assert result == ("/p/1-trailer.mkv", False)
        cut.assert_not_called()

    def test_the_cut_seeks_between_the_keyframe_and_the_next(self, tmp_path):
        result, cut = self._run(tmp_path, keyframes=(5.0, 5.4))
        output = str(tmp_path / "trailarr" / "noband_1-trailer.mkv")
        assert result == (output, True)
        cut.assert_called_once_with("/p/1-trailer.mkv", output, 5.2)

    def test_the_seek_is_at_most_half_a_second_past_the_keyframe(
        self, tmp_path
    ):
        _, cut = self._run(tmp_path, keyframes=(5.0, 9.0))
        assert cut.call_args.args[2] == pytest.approx(5.5)

    def test_a_copy_of_the_wrong_length_is_dropped(self, tmp_path):
        # The copy starts at an earlier keyframe: only 4.5 s shorter.
        result, _ = self._run(tmp_path, durations=(60.0, 55.5 + 0.5))
        assert result == ("/p/1-trailer.mkv", False)
        assert not (tmp_path / "trailarr" / "noband_1-trailer.mkv").exists()

    def test_a_copy_that_still_starts_with_the_card_is_dropped(self, tmp_path):
        result, _ = self._run(tmp_path, band=(5.0, 3.0))
        assert result == ("/p/1-trailer.mkv", False)

    def test_a_failed_cut_removes_the_copy_and_keeps_the_video(self, tmp_path):
        def cut_then_fail(file_path, output_file, seek):
            Path(output_file).write_bytes(b"partial")
            raise Exception("FFMPEG Exception: a bad byte")

        result, _ = self._run(tmp_path, cut=cut_then_fail)
        assert result == ("/p/1-trailer.mkv", False)
        assert not (tmp_path / "trailarr" / "noband_1-trailer.mkv").exists()

    def test_a_job_cancel_propagates(self, tmp_path):
        with pytest.raises(quiv.JobCancelledError):
            self._run(tmp_path, cut=quiv.JobCancelledError("stopped"))

    def test_a_job_cancel_during_the_cut_removes_the_copy(self, tmp_path):
        def cut_then_cancel(file_path, output_file, seek):
            Path(output_file).write_bytes(b"partial")
            raise quiv.JobCancelledError("stopped")

        with pytest.raises(quiv.JobCancelledError):
            self._run(tmp_path, cut=cut_then_cancel)
        assert not (tmp_path / "trailarr" / "noband_1-trailer.mkv").exists()

    def test_a_job_cancel_during_the_check_removes_the_copy(self, tmp_path):
        def cut(file_path, output_file, seek):
            Path(output_file).write_bytes(b"copy")

        with pytest.raises(quiv.JobCancelledError):
            self._run(
                tmp_path,
                band=(5.0, quiv.JobCancelledError("stopped")),
                cut=cut,
            )
        assert not (tmp_path / "trailarr" / "noband_1-trailer.mkv").exists()


@pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")),
    reason="ffmpeg and ffprobe are not installed.",
)
class TestWithRealFfmpeg:
    """A made-up trailer: black, the green card with white text, black,
    then the trailer. Encoded with a keyframe at each scene change, as
    YouTube videos are."""

    @pytest.fixture(params=["mkv", "mp4"])
    def trailer(self, request, tmp_path) -> Path:
        path = tmp_path / f"Movie (2024)-trailer.{request.param}"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "color=black:s=640x360:r=24:d=0.5",
                "-f",
                "lavfi",
                "-i",
                (
                    "color=0x006633:s=640x360:r=24:d=4,"
                    "drawbox=x=140:y=100:w=360:h=160:color=white@0.9:t=fill"
                ),
                "-f",
                "lavfi",
                "-i",
                "color=black:s=640x360:r=24:d=0.5",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=s=640x360:r=24:d=5",
                "-f",
                "lavfi",
                "-i",
                "sine=d=10",
                "-filter_complex",
                "[0][1][2][3]concat=n=4:v=1:a=0[v]",
                "-map",
                "[v]",
                "-map",
                "4:a",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-g",
                "48",
                "-sc_threshold",
                "40",
                "-force_key_frames",
                "5",
                "-c:a",
                "aac",
                "-shortest",
                str(path),
            ],
            check=True,
        )
        return path

    @pytest.fixture(autouse=True)
    def _tools(self, monkeypatch, tmp_path):
        from config.settings import app_settings

        monkeypatch.setattr(
            type(app_settings), "ffmpeg_path", shutil.which("ffmpeg")
        )
        monkeypatch.setattr(
            type(app_settings), "ffprobe_path", shutil.which("ffprobe")
        )
        monkeypatch.setattr(
            "services.trailers.video_analysis.tempfile.gettempdir",
            lambda: str(tmp_path / "tmp"),
        )

    def _duration(self, path: str) -> float:
        out = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "csv=p=0",
                path,
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        return float(out)

    def test_the_card_is_cut(self, trailer):
        output, trimmed = remove_green_band(str(trailer))
        assert trimmed is True
        assert self._duration(output) == pytest.approx(5.0, abs=0.15)
        # The new start has no green card.
        assert get_green_band_end(output) is None

    def test_a_trailer_without_the_card_is_kept(self, tmp_path, trailer):
        clean = tmp_path / "clean-trailer.mkv"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=s=640x360:r=24:d=4",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                str(clean),
            ],
            check=True,
        )
        assert remove_green_band(str(clean)) == (str(clean), False)

    def test_textured_moving_green_at_the_start_is_kept(self, tmp_path):
        """3 seconds of grass-like green that moves, then the trailer."""
        grass = tmp_path / "grass-trailer.mkv"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                (
                    "color=black:s=640x360:r=24:d=3,"
                    "geq=r='20+20*sin(X/7+T*9)':"
                    "g='130+90*sin(X/5+Y/9-T*11)*sin(Y/4+T*5)':"
                    "b='30+25*cos(X/6-Y/8)'"
                ),
                "-f",
                "lavfi",
                "-i",
                "testsrc2=s=640x360:r=24:d=5",
                "-filter_complex",
                "[0][1]concat=n=2:v=1:a=0[v]",
                "-map",
                "[v]",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                str(grass),
            ],
            check=True,
        )
        assert remove_green_band(str(grass)) == (str(grass), False)
