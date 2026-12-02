"""The `{video_name}` placeholder for file and folder names (#763).

When a media item has two videos of one type, such as TMDB's "Official
Trailer" and "New Trailer", the file names said only `trailer` and
`trailer 2`, and Plex and Jellyfin showed the second as "Movie (2024) 2".
The placeholder writes the name of the video.
"""

import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from database.models.trailerprofile import VALID_FILE_DICT
from services.trailers import trailer_file
from services.trailers.trailer import _video_name
from services.trailers.trailer_file import (
    get_trailer_filename,
    move_trailer_to_folder,
)
from services.trailers.video_analysis import VideoInfo, get_media_info

from tests.services.trailers.test_trailer_file_video_types import (
    _media,
    _profile,
)


def _video_info(title: str = "") -> VideoInfo:
    now = datetime.now(timezone.utc)
    return VideoInfo(
        name="t.mkv",
        file_path="t.mkv",
        format_name="mkv",
        streams=[],
        title=title,
        created_at=now,
        updated_at=now,
    )


class TestTheToken:
    def test_the_name_goes_into_the_file_name(self, tmp_path):
        profile = _profile(
            "trailer", file_name="{title} ({year}) - {video_name}-{video_type}.{ext}"
        )
        name = get_trailer_filename(
            _media(tmp_path), profile, "mkv", 1, video_name="New Trailer"
        )
        assert name == "Test Movie (2020) - New Trailer-trailer.mkv"

    def test_a_slash_does_not_make_a_folder(self, tmp_path):
        profile = _profile("trailer", file_name="{video_name}.{ext}")
        name = get_trailer_filename(
            _media(tmp_path), profile, "mkv", 1, video_name='Part 1/2: "Final"'
        )
        assert "/" not in name
        assert ":" not in name
        assert name == "Part 1 2 Final.mkv"

    @pytest.mark.parametrize("name", ["/../", "..", ".", " . ", "../", "-..-"])
    def test_a_name_never_becomes_a_parent_folder(self, name):
        """#767 review: '/../' cleaned to '..', and the folder template
        `{media_folder}/{video_name}` then pointed at the parent folder."""
        assert trailer_file._clean_video_name(name) == ""

    def test_dots_inside_a_name_stay(self):
        assert trailer_file._clean_video_name("Vol. 2/3") == "Vol. 2 3"

    def test_a_dot_name_keeps_the_download_in_the_media_folder(self, tmp_path):
        src = tmp_path / "src.mkv"
        src.write_bytes(b"x")
        profile = _profile("trailer", folder_enabled=False)
        profile.custom_folder = "{media_folder}/{video_name}"
        with patch.object(
            trailer_file, "get_folder_permissions", return_value=None
        ):
            dst = move_trailer_to_folder(
                src, _media(tmp_path), profile, video_name="/../"
            )
        assert Path(dst).resolve().parent == tmp_path.resolve()

    def test_an_unknown_name_writes_nothing(self, tmp_path):
        profile = _profile("trailer", file_name="{title}{video_name}.{ext}")
        name = get_trailer_filename(_media(tmp_path), profile, "mkv", 1)
        assert name == "Test Movie.mkv"

    def test_the_folder_template_takes_the_name(self, tmp_path):
        src = tmp_path / "src.mkv"
        src.write_bytes(b"x")
        profile = _profile("trailer", folder_enabled=False)
        profile.custom_folder = "{media_folder}/{video_name}"
        with patch.object(
            trailer_file, "get_folder_permissions", return_value=None
        ):
            dst = move_trailer_to_folder(
                src, _media(tmp_path), profile, video_name="Teaser/Final"
            )
        assert Path(dst).parent == tmp_path / "Teaser Final"

    def test_a_profile_accepts_the_token(self):
        assert "video_name" in VALID_FILE_DICT
        "{title} - {video_name}.{ext}".format(**VALID_FILE_DICT)


class TestWhereTheNameComesFrom:
    PKG = "services.trailers.trailer.video_manager.read_for_media"

    @staticmethod
    def _row(video_id: str, name: str):
        return SimpleNamespace(video_id=video_id, name=name)

    def test_the_known_video_name_comes_first(self):
        media = MagicMock(id=1, title="M")
        with patch(
            self.PKG,
            return_value=[self._row("a", "Official Trailer"), self._row("b", "New Trailer")],
        ):
            assert _video_name(media, "b", _video_info("YT title")) == "New Trailer"

    def test_the_title_in_the_file_is_next(self):
        """A search result or a pasted link has no name in the list."""
        media = MagicMock(id=1, title="M")
        with patch(self.PKG, return_value=[self._row("b", "")]):
            assert _video_name(media, "b", _video_info("YT title")) == "YT title"

    def test_empty_when_nothing_is_known(self):
        media = MagicMock(id=1, title="M")
        with patch(self.PKG, return_value=[]):
            assert _video_name(media, "b", None) == ""

    def test_a_failing_read_falls_back_to_the_file(self):
        media = MagicMock(id=1, title="M")
        with patch(self.PKG, side_effect=RuntimeError("db gone")):
            assert _video_name(media, "b", _video_info("YT title")) == "YT title"


class TestTheTitleInTheFile:
    def _probe(self, tmp_path, tags: dict) -> VideoInfo | None:
        file = tmp_path / "t.mkv"
        file.write_bytes(b"x")
        out = json.dumps({"format": {"duration": "60", "tags": tags}, "streams": []})
        with patch(
            "services.trailers.video_analysis.quiv.run_subprocess",
            return_value=SimpleNamespace(returncode=0, stdout=out, stderr=""),
        ):
            return get_media_info(str(file))

    @pytest.mark.parametrize("key", ["title", "TITLE"])
    def test_the_title_tag_is_read(self, tmp_path, key):
        info = self._probe(tmp_path, {key: " New Trailer "})
        assert info is not None
        assert info.title == "New Trailer"

    def test_a_short_title_is_not_read_as_the_youtube_id(self, tmp_path):
        """'NewTrailer1' has 11 letters, the length of a YouTube id."""
        info = self._probe(
            tmp_path,
            {"title": "NewTrailer1", "comment": "https://www.youtube.com/watch?v=KbWtUJjMj3Y"},
        )
        assert info is not None
        assert info.title == "NewTrailer1"
        assert info.youtube_id == "KbWtUJjMj3Y"
