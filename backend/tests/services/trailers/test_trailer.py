"""Tests for trailer.py functions in the download_trailer flow."""

import pytest
from unittest.mock import patch, MagicMock, AsyncMock
from datetime import datetime, timezone

from services.trailers.video_analysis import VideoInfo, StreamInfo
from exceptions import DownloadFailedError


# Fixtures for test data
@pytest.fixture
def mock_media():
    """Create a mock MediaRead object."""
    media = MagicMock()
    media.id = 1
    media.title = "Test Movie"
    media.year = 2024
    media.is_movie = True
    media.folder_path = "/media/movies/Test Movie (2024)"
    media.media_filename = "Test.Movie.2024.1080p.mkv"
    media.language = "en"
    media.monitor = True
    media.downloads = []  # No active downloads yet
    media.plex_connection_id = (
        None  # Not Plex-linked; keeps _check_plex_trailer from hitting the API
    )
    media.model_dump.return_value = {
        "id": 1,
        "title": "Test Movie",
        "year": 2024,
        "is_movie": True,
        "folder_path": "/media/movies/Test Movie (2024)",
        "media_filename": "Test.Movie.2024.1080p.mkv",
        "language": "en",
    }
    return media


@pytest.fixture
def mock_profile():
    """Create a mock TrailerProfileRead object."""
    profile = MagicMock()
    profile.id = 1
    profile.file_name = "{title}-trailer.{ext}"
    profile.file_format = "mp4"
    profile.folder_enabled = True
    profile.folder_name = "Trailers"
    profile.custom_folder = "{media_folder}"
    profile.video_resolution = 1080
    profile.video_format = "h264"
    profile.audio_format = "aac"
    profile.min_duration = 30
    profile.max_duration = 300
    profile.video_type = "trailer"
    profile.always_search = False
    profile.remove_silence = False
    profile.remove_green_band = False
    profile.skip_if_plex_trailer = (
        False  # Not testing Plex skip; keeps _check_plex_trailer inactive
    )
    return profile


@pytest.fixture
def mock_video_info():
    """Create a mock VideoInfo object."""
    return VideoInfo(
        name="test_trailer.mp4",
        file_path="/tmp/test_trailer.mp4",
        format_name="mp4",
        duration_seconds=120,
        duration="0:02:00",
        size=50000000,
        bitrate="3.3 Mbps",
        streams=[
            StreamInfo(
                index=0,
                codec_type="video",
                codec_name="h264",
                coded_height=1080,
                coded_width=1920,
            ),
            StreamInfo(
                index=1,
                codec_type="audio",
                codec_name="aac",
                audio_channels=2,
                sample_rate=48000,
            ),
        ],
        youtube_id="dQw4w9WgXcQ",
        youtube_channel="TestChannel",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )


# Private functions (__record_download_facts, __download_and_verify_trailer)
# are tested through the public download_trailer interface


class TestDownloadTrailer:
    """Tests for download_trailer async function."""

    @pytest.mark.asyncio
    @patch("services.trailers.trailer.trailer_search.get_video_id")
    @patch("services.trailers.trailer.download_video")
    @patch("services.trailers.trailer.trailer_file.verify_download")
    @patch("services.trailers.trailer.trailer_file.move_trailer_to_folder")
    @patch(
        "services.trailers.trailer.record_new_trailer_download",
        new_callable=AsyncMock,
    )
    @patch("services.trailers.trailer.event_manager.track_trailer_downloaded")
    @patch("services.trailers.trailer.media_manager.update_download_facts")
    @patch(
        "services.trailers.trailer.websockets.ws_manager.broadcast",
        new_callable=AsyncMock,
    )
    async def test_successful_download(
        self,
        mock_broadcast,
        mock_update_facts,
        mock_track_download,
        mock_record,
        mock_move,
        mock_verify,
        mock_download,
        mock_get_video_id,
        mock_media,
        mock_profile,
        mock_video_info,
    ):
        """Successfully downloads trailer and returns True."""
        mock_get_video_id.return_value = "dQw4w9WgXcQ"
        mock_download.return_value = "/tmp/test-trailer.mp4"
        mock_verify.return_value = (True, mock_video_info)
        mock_move.return_value = "/media/movies/Test/Trailers/trailer.mp4"

        from services.trailers.trailer import download_trailer

        result = await download_trailer(mock_media, mock_profile)

        assert result is True
        mock_get_video_id.assert_called_once()
        mock_download.assert_called_once()
        mock_verify.assert_called_once()
        mock_move.assert_called_once()
        mock_record.assert_called_once()

    @pytest.mark.asyncio
    @patch("services.trailers.trailer.event_manager.track_youtube_id_changed")
    @patch("services.trailers.trailer.event_manager.track_monitor_changed")
    @patch("services.trailers.trailer.trailer_search.get_video_id")
    @patch("services.trailers.trailer.download_video")
    @patch("services.trailers.trailer.trailer_file.verify_download")
    @patch("services.trailers.trailer.trailer_file.move_trailer_to_folder")
    @patch(
        "services.trailers.trailer.record_new_trailer_download",
        new_callable=AsyncMock,
    )
    @patch("services.trailers.trailer.event_manager.track_trailer_downloaded")
    @patch("services.trailers.trailer.media_manager.update_download_facts")
    @patch(
        "services.trailers.trailer.websockets.ws_manager.broadcast",
        new_callable=AsyncMock,
    )
    async def test_downloaded_event_logged_before_facts_write(
        self,
        mock_broadcast,
        mock_update_facts,
        mock_track_download,
        mock_record,
        mock_move,
        mock_verify,
        mock_download,
        mock_get_video_id,
        mock_track_monitor,
        mock_track_yt_id,
        mock_media,
        mock_profile,
        mock_video_info,
    ):
        """Trailer Downloaded event fires before the download-facts write,
        so events it logs (e.g. YouTube ID Changed) appear after it."""
        mock_get_video_id.return_value = "dQw4w9WgXcQ"
        mock_download.return_value = "/tmp/test-trailer.mp4"
        mock_verify.return_value = (True, mock_video_info)
        mock_move.return_value = "/media/movies/Test/Trailers/trailer.mp4"

        manager = MagicMock()
        manager.attach_mock(mock_update_facts, "update_facts")
        manager.attach_mock(mock_track_download, "track_download")

        from services.trailers.trailer import download_trailer

        result = await download_trailer(mock_media, mock_profile)

        assert result is True
        call_names = [name for name, *_ in manager.mock_calls]
        # Phase 3: no DOWNLOADING write at start (in-flight registry)
        assert call_names == [
            "track_download",  # Trailer Downloaded event
            "update_facts",  # download-facts write last
        ]
        update = manager.mock_calls[-1].args[0]
        assert update.downloaded_at is not None
        # Phase 9 (H9): the facts write carries no YouTube id any more.
        assert not hasattr(update, "yt_id")

    @pytest.mark.asyncio
    @patch("services.trailers.trailer.trailer_search.get_video_id")
    async def test_raises_error_when_no_video_id(
        self, mock_get_video_id, mock_media, mock_profile
    ):
        """Raises DownloadFailedError when no trailer found."""
        mock_get_video_id.return_value = None

        from services.trailers.trailer import download_trailer

        with pytest.raises(DownloadFailedError, match="found no trailer"):
            await download_trailer(mock_media, mock_profile)

    @pytest.mark.asyncio
    @patch("services.trailers.trailer.trailer_search.get_video_id")
    @patch("services.trailers.trailer.download_video")
    @patch("services.trailers.trailer.trailer_file.verify_download")
    @patch("services.trailers.trailer.media_manager.update_download_facts")
    async def test_retries_on_failure(
        self,
        mock_update_facts,
        mock_verify,
        mock_download,
        mock_get_video_id,
        mock_media,
        mock_profile,
    ):
        """Retries download on failure with different video ID."""
        mock_get_video_id.side_effect = ["vid1", "vid2", "vid3"]
        mock_download.return_value = "/tmp/test-trailer.mp4"
        mock_verify.return_value = (False, None)

        from services.trailers.trailer import download_trailer

        with pytest.raises(DownloadFailedError):
            await download_trailer(mock_media, mock_profile, retry_count=2)

        # Should have tried 3 times (initial + 2 retries)
        assert mock_get_video_id.call_count == 3

    @pytest.mark.asyncio
    @patch("services.trailers.trailer.trailer_search.get_video_id")
    @patch("services.trailers.trailer.download_video")
    @patch("services.trailers.trailer.trailer_file.verify_download")
    @patch("services.trailers.trailer.trailer_file.move_trailer_to_folder")
    @patch(
        "services.trailers.trailer.record_new_trailer_download",
        new_callable=AsyncMock,
    )
    @patch("services.trailers.trailer.event_manager.track_trailer_downloaded")
    @patch("services.trailers.trailer.media_manager.update_download_facts")
    @patch(
        "services.trailers.trailer.websockets.ws_manager.broadcast",
        new_callable=AsyncMock,
    )
    async def test_excludes_existing_trailer_id(
        self,
        mock_broadcast,
        mock_update_facts,
        mock_track_download,
        mock_record,
        mock_move,
        mock_verify,
        mock_download,
        mock_get_video_id,
        mock_media,
        mock_profile,
        mock_video_info,
    ):
        """A video THIS profile already has on disk is not offered again.

        Phase 8 reads the ids from the downloads themselves. Reading the
        single `media.youtube_trailer_id` saw only the last video, so a
        second profile could be handed a video the item already had.
        Phase 9 makes the skip per profile: a 4K profile wants the same
        video that the 1080p profile has, so another profile's download
        is not a reason to skip it."""
        mock_media.downloads = [
            MagicMock(file_exists=True, youtube_id="existing_id", profile_id=1),
            MagicMock(
                file_exists=True, youtube_id="another_existing", profile_id=1
            ),
            MagicMock(file_exists=False, youtube_id="deleted_one", profile_id=1),
            MagicMock(
                file_exists=True, youtube_id="other_profiles", profile_id=2
            ),
        ]
        mock_get_video_id.return_value = "new_video_id"
        mock_download.return_value = "/tmp/test-trailer.mp4"
        mock_verify.return_value = (True, mock_video_info)
        mock_move.return_value = "/media/Test/Trailers/trailer.mp4"

        from services.trailers.trailer import download_trailer

        await download_trailer(mock_media, mock_profile)

        exclude = mock_get_video_id.call_args[0][2]
        assert "existing_id" in exclude
        assert "another_existing" in exclude
        # A download whose file is gone is not a reason to skip the video.
        assert "deleted_one" not in exclude
        # Another profile's download is not either (per-profile skip).
        assert "other_profiles" not in exclude

    @pytest.mark.asyncio
    @patch("services.trailers.trailer.trailer_search.get_video_id")
    @patch("services.trailers.trailer.download_video")
    @patch("services.trailers.trailer.trailer_file.verify_download")
    @patch("services.trailers.trailer.trailer_file.move_trailer_to_folder")
    @patch(
        "services.trailers.trailer.record_new_trailer_download",
        new_callable=AsyncMock,
    )
    @patch("services.trailers.trailer.event_manager.track_trailer_downloaded")
    @patch("services.trailers.trailer.media_manager.update_download_facts")
    @patch(
        "services.trailers.trailer.websockets.ws_manager.broadcast",
        new_callable=AsyncMock,
    )
    async def test_always_search_ignores_existing_id(
        self,
        mock_broadcast,
        mock_update_facts,
        mock_track_download,
        mock_record,
        mock_move,
        mock_verify,
        mock_download,
        mock_get_video_id,
        mock_media,
        mock_profile,
        mock_video_info,
    ):
        """`Always Search` is the resolver's rule: the download asks it
        once and does not pick a video itself."""
        mock_profile.always_search = True
        mock_get_video_id.return_value = "new_video_id"
        mock_download.return_value = "/tmp/test-trailer.mp4"
        mock_verify.return_value = (True, mock_video_info)
        mock_move.return_value = "/media/Test/Trailers/trailer.mp4"

        from services.trailers.trailer import download_trailer

        await download_trailer(mock_media, mock_profile)

        mock_get_video_id.assert_called_once()

    @pytest.mark.asyncio
    @patch("services.trailers.trailer.trailer_search.get_video_id")
    @patch("services.trailers.trailer.download_video")
    @patch("services.trailers.trailer.trailer_file.verify_download")
    @patch("services.trailers.trailer.video_analysis.remove_silence_at_end")
    @patch("services.trailers.trailer.video_analysis.get_media_info")
    @patch("services.trailers.trailer.trailer_file.move_trailer_to_folder")
    @patch(
        "services.trailers.trailer.record_new_trailer_download",
        new_callable=AsyncMock,
    )
    @patch("services.trailers.trailer.event_manager.track_trailer_downloaded")
    @patch("services.trailers.trailer.media_manager.update_download_facts")
    @patch(
        "services.trailers.trailer.websockets.ws_manager.broadcast",
        new_callable=AsyncMock,
    )
    async def test_removes_silence_when_enabled(
        self,
        mock_broadcast,
        mock_update_facts,
        mock_track_download,
        mock_record,
        mock_move,
        mock_get_new_info,
        mock_remove_silence,
        mock_verify,
        mock_download,
        mock_get_video_id,
        mock_media,
        mock_profile,
        mock_video_info,
    ):
        """Removes silence from trailer when remove_silence is enabled."""
        mock_profile.remove_silence = True
        mock_get_video_id.return_value = "video_id"
        mock_download.return_value = "/tmp/test-trailer.mp4"
        mock_verify.return_value = (True, mock_video_info)
        mock_remove_silence.return_value = ("/tmp/trimmed-trailer.mp4", True)
        mock_get_new_info.return_value = mock_video_info
        mock_move.return_value = "/media/Test/Trailers/trailer.mp4"

        from services.trailers.trailer import download_trailer

        await download_trailer(mock_media, mock_profile)

        mock_remove_silence.assert_called_once()
        # Should re-analyze after trimming
        mock_get_new_info.assert_called_once()

    @pytest.mark.asyncio
    @patch("services.trailers.trailer.trailer_search.get_video_id")
    @patch("services.trailers.trailer.download_video")
    @patch("services.trailers.trailer.trailer_file.verify_download")
    @patch("services.trailers.trailer.trailer_file.move_trailer_to_folder")
    @patch(
        "services.trailers.trailer.record_new_trailer_download",
        new_callable=AsyncMock,
    )
    @patch("services.trailers.trailer.event_manager.track_trailer_downloaded")
    @patch("services.trailers.trailer.media_manager.update_download_facts")
    @patch(
        "services.trailers.trailer.websockets.ws_manager.broadcast",
        new_callable=AsyncMock,
    )
    async def test_passes_video_info_to_move_and_record(
        self,
        mock_broadcast,
        mock_update_facts,
        mock_track_download,
        mock_record,
        mock_move,
        mock_verify,
        mock_download,
        mock_get_video_id,
        mock_media,
        mock_profile,
        mock_video_info,
    ):
        """Passes video_info to move_trailer_to_folder and record_new_trailer_download."""
        mock_get_video_id.return_value = "video_id"
        mock_download.return_value = "/tmp/test-trailer.mp4"
        mock_verify.return_value = (True, mock_video_info)
        mock_move.return_value = "/media/Test/Trailers/trailer.mp4"

        from services.trailers.trailer import download_trailer

        await download_trailer(mock_media, mock_profile)

        # Verify video_info was passed to move_trailer_to_folder
        move_call_args = mock_move.call_args
        assert (
            move_call_args[0][3] == mock_video_info
            or move_call_args.kwargs.get("video_info") == mock_video_info
        )

        # Verify video_info was passed to record_new_trailer_download
        record_call_args = mock_record.call_args
        # Check if video_info is in positional or keyword args
        assert (
            mock_video_info in record_call_args[0]
            or record_call_args.kwargs.get("video_info") == mock_video_info
        )

    @pytest.mark.asyncio
    @patch("services.trailers.trailer.attempt_manager.clear")
    @patch("services.trailers.trailer.trailer_search.get_video_id")
    @patch("services.trailers.trailer.download_video")
    @patch("services.trailers.trailer.trailer_file.verify_download")
    @patch("services.trailers.trailer.trailer_file.move_trailer_to_folder")
    @patch(
        "services.trailers.trailer.record_new_trailer_download",
        new_callable=AsyncMock,
    )
    @patch("services.trailers.trailer.event_manager.track_trailer_downloaded")
    @patch("services.trailers.trailer.media_manager.update_download_facts")
    @patch(
        "services.trailers.trailer.websockets.ws_manager.broadcast",
        new_callable=AsyncMock,
    )
    async def test_a_season_download_records_its_season(
        self,
        mock_broadcast,
        mock_update_facts,
        mock_track_download,
        mock_record,
        mock_move,
        mock_verify,
        mock_download,
        mock_get_video_id,
        mock_clear,
        mock_media,
        mock_profile,
        mock_video_info,
    ):
        """Phase 10: the download of a season unit records the season, and
        clears the attempt of that unit only."""
        mock_get_video_id.return_value = "video_id"
        mock_download.return_value = "/tmp/test-trailer.mp4"
        mock_verify.return_value = (True, mock_video_info)
        mock_move.return_value = "/media/Test/Trailers/trailer.mp4"

        from services.trailers.trailer import download_trailer

        assert await download_trailer(mock_media, mock_profile, season=2)

        assert mock_record.call_args.kwargs["season_number"] == 2
        mock_clear.assert_called_once_with(
            mock_media.id, mock_profile.id, unit="s02"
        )


class TestDownloadTrailerRetryBehavior:
    """Tests for download_trailer retry behavior."""

    @pytest.mark.asyncio
    @patch("services.trailers.trailer.trailer_search.get_video_id")
    @patch("services.trailers.trailer.download_video")
    @patch("services.trailers.trailer.media_manager.update_download_facts")
    async def test_excludes_failed_video_id_on_retry(
        self,
        mock_update_facts,
        mock_download,
        mock_get_video_id,
        mock_media,
        mock_profile,
    ):
        """Adds failed video ID to exclude list on retry."""
        mock_get_video_id.side_effect = ["first_id", "second_id", "third_id"]
        mock_download.side_effect = DownloadFailedError("Download failed")

        from services.trailers.trailer import download_trailer

        with pytest.raises(DownloadFailedError):
            await download_trailer(mock_media, mock_profile, retry_count=2)

        # Should have tried 3 times (initial + 2 retries)
        calls = mock_get_video_id.call_args_list
        assert len(calls) == 3

        # Exclude list accumulates failed IDs across retries
        # Second call should have first_id in its exclude list
        second_exclude = calls[1][0][2]
        assert "first_id" in second_exclude

        # Third call should have both first_id and second_id
        third_exclude = calls[2][0][2]
        assert "first_id" in third_exclude
        assert "second_id" in third_exclude

    @pytest.mark.asyncio
    @patch("services.trailers.trailer.trailer_search.get_video_id")
    @patch("services.trailers.trailer.download_video")
    @patch("services.trailers.trailer.trailer_file.verify_download")
    @patch("services.trailers.trailer.trailer_file.move_trailer_to_folder")
    @patch("services.trailers.trailer.media_manager.update_download_facts")
    async def test_a_refused_folder_write_does_not_try_another_video(
        self,
        mock_update_facts,
        mock_move,
        mock_verify,
        mock_download,
        mock_get_video_id,
        mock_media,
        mock_profile,
    ):
        """A folder that refuses the file says nothing about the video:
        no retry with the next candidate, and the error names the folder
        and the fix, with the video that the attempt used."""
        import errno

        mock_get_video_id.side_effect = ["first_id", "second_id", "third_id"]
        mock_download.return_value = "/tmp/test-trailer.mp4"
        mock_verify.return_value = (True, {"duration": 90})
        mock_move.side_effect = PermissionError(
            errno.EACCES, "Permission denied", "/media/tv/Show (2026)/Trailers"
        )

        from services.trailers.trailer import download_trailer

        with pytest.raises(DownloadFailedError) as exc:
            await download_trailer(mock_media, mock_profile, retry_count=2)

        assert mock_get_video_id.call_count == 1
        assert mock_download.call_count == 1
        assert "/media/tv/Show (2026)/Trailers" in str(exc.value)
        assert "PUID" in str(exc.value)
        assert exc.value.video_id == "first_id"

    @pytest.mark.asyncio
    @patch("services.trailers.trailer.trailer_search.get_video_id")
    @patch("services.trailers.trailer.download_video")
    @patch("services.trailers.trailer.trailer_file.verify_download")
    @patch("services.trailers.trailer.media_manager.update_download_facts")
    async def test_no_retry_when_retry_count_is_zero(
        self,
        mock_update_facts,
        mock_verify,
        mock_download,
        mock_get_video_id,
        mock_media,
        mock_profile,
    ):
        """Doesn't retry when retry_count is 0."""
        mock_get_video_id.return_value = "video_id"
        mock_download.return_value = "/tmp/test.mp4"
        mock_verify.return_value = (False, None)

        from services.trailers.trailer import download_trailer

        with pytest.raises(DownloadFailedError):
            await download_trailer(mock_media, mock_profile, retry_count=0)

        # Should only be called once
        assert mock_get_video_id.call_count == 1


class TestDownloadTrailerChosenVideo:
    """Phase 9 (H9): a manual download names its video. Before, the API put
    the id on `media.youtube_trailer_id`, which the Phase 8 resolver no
    longer read, so a chosen video was silently ignored."""

    @pytest.mark.asyncio
    @patch("services.trailers.trailer.trailer_search.get_video_id")
    @patch("services.trailers.trailer.download_video")
    @patch("services.trailers.trailer.trailer_file.verify_download")
    @patch("services.trailers.trailer.trailer_file.move_trailer_to_folder")
    @patch(
        "services.trailers.trailer.record_new_trailer_download",
        new_callable=AsyncMock,
    )
    @patch("services.trailers.trailer.event_manager.track_trailer_downloaded")
    @patch("services.trailers.trailer.media_manager.update_download_facts")
    @patch(
        "services.trailers.trailer.websockets.ws_manager.broadcast",
        new_callable=AsyncMock,
    )
    async def test_a_chosen_video_skips_the_resolver(
        self,
        mock_broadcast,
        mock_update_facts,
        mock_track_download,
        mock_record,
        mock_move,
        mock_verify,
        mock_download,
        mock_get_video_id,
        mock_media,
        mock_profile,
        mock_video_info,
    ):
        from services.trailers.trailer import download_trailer

        mock_download.return_value = "/tmp/test-trailer.mp4"
        mock_verify.return_value = (True, mock_video_info)
        mock_move.return_value = "/media/Test/Trailers/trailer.mp4"

        result = await download_trailer(
            mock_media, mock_profile, video_id="chosen0000a"
        )

        assert result is True
        mock_get_video_id.assert_not_called()
        # The chosen id reaches yt-dlp, the file name token and the record.
        assert "chosen0000a" in mock_download.call_args[0][0]
        assert mock_move.call_args.kwargs["video_id"] == "chosen0000a"
        assert mock_record.call_args[0][3] == "chosen0000a"

    @pytest.mark.asyncio
    @patch("services.trailers.trailer.trailer_search.get_video_id")
    @patch("services.trailers.trailer.download_video")
    @patch(
        "services.trailers.trailer.websockets.ws_manager.broadcast",
        new_callable=AsyncMock,
    )
    async def test_the_failed_video_travels_on_the_error(
        self,
        mock_broadcast,
        mock_download,
        mock_get_video_id,
        mock_media,
        mock_profile,
    ):
        """The download task records the video an attempt used from the
        error, so the resolver can put it last on the next run."""
        from services.trailers.trailer import download_trailer

        mock_get_video_id.return_value = "failing000a"
        mock_download.side_effect = RuntimeError("yt-dlp failed")

        with pytest.raises(DownloadFailedError) as exc:
            await download_trailer(mock_media, mock_profile, retry_count=0)

        assert exc.value.video_id == "failing000a"


class TestDownloadTrailerDownloadFacts:
    """Tests for the download-facts write during download."""

    @pytest.mark.asyncio
    @patch("services.trailers.trailer.trailer_search.get_video_id")
    @patch("services.trailers.trailer.download_video")
    @patch("services.trailers.trailer.trailer_file.verify_download")
    @patch("services.trailers.trailer.trailer_file.move_trailer_to_folder")
    @patch(
        "services.trailers.trailer.record_new_trailer_download",
        new_callable=AsyncMock,
    )
    @patch("services.trailers.trailer.event_manager.track_trailer_downloaded")
    @patch("services.trailers.trailer.media_manager.update_download_facts")
    @patch(
        "services.trailers.trailer.websockets.ws_manager.broadcast",
        new_callable=AsyncMock,
    )
    async def test_downloading_is_runtime_only_facts_written_once(
        self,
        mock_broadcast,
        mock_update_facts,
        mock_track_download,
        mock_record,
        mock_move,
        mock_verify,
        mock_download,
        mock_get_video_id,
        mock_media,
        mock_profile,
        mock_video_info,
    ):
        """Phase 3: DOWNLOADING is never written to the DB — only the
        download-facts write happens on success; the in-flight state
        lives in the registry and is broadcast over the websocket."""
        from services.trailers.inflight import inflight_registry
        from services.trailers.trailer import download_trailer

        mock_get_video_id.return_value = "video_id"
        mock_download.return_value = "/tmp/test-trailer.mp4"
        mock_verify.return_value = (True, mock_video_info)
        mock_move.return_value = "/media/Test/Trailers/trailer.mp4"

        await download_trailer(mock_media, mock_profile)

        # Exactly one facts write on success — no DOWNLOADING write
        assert mock_update_facts.call_count == 1
        update = mock_update_facts.call_args[0][0]
        assert update.downloaded_at is not None
        assert not hasattr(update, "yt_id")

        # Registry is empty once the download completes
        assert inflight_registry.snapshot() == {}

        # Both the start and the completion broadcast refresh the overlay
        reloads = [
            call.kwargs.get("reload", "")
            for call in mock_broadcast.call_args_list
        ]
        assert any("downloading" in reload for reload in reloads)
        assert any(
            "downloads" in reload and "media" in reload for reload in reloads
        )

    @pytest.mark.asyncio
    @patch("services.trailers.trailer.trailer_search.get_video_id")
    @patch("services.trailers.trailer.download_video")
    @patch("services.trailers.trailer.media_manager.update_download_facts")
    async def test_no_media_write_on_final_failure(
        self,
        mock_update_facts,
        mock_download,
        mock_get_video_id,
        mock_media,
        mock_profile,
    ):
        """Phase 5: failure writes nothing to media — download rows are the
        only record of downloaded-ness."""
        mock_get_video_id.return_value = "video_id"
        mock_download.side_effect = DownloadFailedError("Download failed")

        from services.trailers.trailer import download_trailer

        with pytest.raises(DownloadFailedError):
            await download_trailer(mock_media, mock_profile, retry_count=0)

        # No download-facts write on failure
        mock_update_facts.assert_not_called()

        # Failure must never leave an in-flight entry behind (W3: a crash or
        # failure can't produce a stuck DOWNLOADING state anywhere)
        from services.trailers.inflight import download_slot, inflight_registry

        assert inflight_registry.snapshot() == {}
        # H27: a failed download gives the slot back for the next one
        assert not download_slot.is_busy()

    @pytest.mark.asyncio
    @patch("services.trailers.trailer.trailer_search.get_video_id")
    @patch("services.trailers.trailer.download_video")
    @patch(
        "services.trailers.trailer.websockets.ws_manager.broadcast",
        new_callable=AsyncMock,
    )
    async def test_stop_while_queued_skips_the_download(
        self,
        mock_broadcast,
        mock_download,
        mock_get_video_id,
        mock_media,
        mock_profile,
    ):
        """H27 (#762): a download that waits for the slot is queued, not
        downloading. A stop during the wait ends it without yt-dlp."""
        import threading

        from services.trailers.inflight import download_slot, inflight_registry
        from services.trailers.trailer import download_trailer

        mock_get_video_id.return_value = "video_id"
        stop_event = threading.Event()
        # The stop comes while the download waits for the slot.
        timer = threading.Timer(0.2, stop_event.set)

        # Another download holds the slot.
        with download_slot.hold() as has_slot:
            assert has_slot
            timer.start()
            result = await download_trailer(
                mock_media, mock_profile, stop_event=stop_event
            )
        timer.join()

        assert result is False
        mock_download.assert_not_called()
        assert inflight_registry.snapshot() == {}
        assert inflight_registry.queued_snapshot() == {}
        # The slot was busy, so the UI was told that the download waits.
        messages = [call.args[0] for call in mock_broadcast.call_args_list]
        assert any("queued" in message for message in messages)


class TestCheckPlexTrailer:
    """Tests for _check_plex_trailer helper."""

    @pytest.fixture
    def mock_media_plex(self):
        media = MagicMock()
        media.id = 1
        media.title = "Test Movie"
        media.plex_connection_id = 10
        media.plex_rating_key = "123"
        media.plex_trailer = (
            None  # Simulate unscanned item so the API fast-path is skipped
        )
        return media

    @pytest.fixture
    def mock_profile_plex(self):
        profile = MagicMock()
        profile.video_type = "trailer"
        profile.skip_if_plex_trailer = True
        profile.skip_if_plex_trailer_resolution = 0
        return profile

    @pytest.mark.asyncio
    async def test_returns_false_when_flag_disabled(
        self, mock_media_plex, mock_profile_plex
    ):
        """Returns False immediately when skip_if_plex_trailer is False."""
        mock_profile_plex.skip_if_plex_trailer = False
        from services.trailers.trailer import _check_plex_trailer

        result = await _check_plex_trailer(mock_media_plex, mock_profile_plex)
        assert result is False

    @pytest.mark.asyncio
    async def test_returns_false_when_no_plex_connection(
        self, mock_media_plex, mock_profile_plex
    ):
        """Returns False when media has no plex_connection_id."""
        mock_media_plex.plex_connection_id = None
        from services.trailers.trailer import _check_plex_trailer

        result = await _check_plex_trailer(mock_media_plex, mock_profile_plex)
        assert result is False

    @pytest.mark.asyncio
    async def test_returns_false_when_no_plex_rating_key(
        self, mock_media_plex, mock_profile_plex
    ):
        """Returns False when media has no plex_rating_key."""
        mock_media_plex.plex_rating_key = None
        from services.trailers.trailer import _check_plex_trailer

        result = await _check_plex_trailer(mock_media_plex, mock_profile_plex)
        assert result is False

    @pytest.mark.asyncio
    @patch("services.trailers.trailer.connection_manager.read")
    @patch(
        "services.connections.plex.api_manager.PlexAPI.get_library_item_extras",
        new_callable=AsyncMock,
    )
    @patch("services.trailers.trailer.media_manager.update_plex_trailer")
    async def test_returns_true_and_updates_db_when_trailer_found(
        self,
        mock_update_plex_trailer,
        mock_get_extras,
        mock_read_conn,
        mock_media_plex,
        mock_profile_plex,
    ):
        """Returns True and saves plex_trailer=True when Plex has a trailer extra."""
        from database.models.connection import ArrType
        from services.connections.plex.models import PlexMediaExtra

        mock_conn = MagicMock()
        mock_conn.arr_type = ArrType.PLEX
        mock_conn.url = "http://plex"
        mock_conn.api_key = "token"
        mock_read_conn.return_value = mock_conn

        trailer_extra = PlexMediaExtra(
            subtype="trailer", title="Official Trailer"
        )
        mock_get_extras.return_value = [trailer_extra]

        from services.trailers.trailer import _check_plex_trailer

        result = await _check_plex_trailer(mock_media_plex, mock_profile_plex)

        assert result is True
        mock_update_plex_trailer.assert_called_once_with(
            mock_media_plex.id, True
        )

    @pytest.mark.asyncio
    @patch("services.trailers.trailer.connection_manager.read")
    @patch(
        "services.connections.plex.api_manager.PlexAPI.get_library_item_extras",
        new_callable=AsyncMock,
    )
    @patch("services.trailers.trailer.media_manager.update_plex_trailer")
    async def test_returns_false_and_updates_db_when_no_trailer(
        self,
        mock_update_plex_trailer,
        mock_get_extras,
        mock_read_conn,
        mock_media_plex,
        mock_profile_plex,
    ):
        """Returns False and saves plex_trailer=False when Plex has no trailer extra."""
        from database.models.connection import ArrType
        from services.connections.plex.models import PlexMediaExtra

        mock_conn = MagicMock()
        mock_conn.arr_type = ArrType.PLEX
        mock_conn.url = "http://plex"
        mock_conn.api_key = "token"
        mock_read_conn.return_value = mock_conn

        featurette = PlexMediaExtra(
            subtype="featurette", title="Behind the Scenes"
        )
        mock_get_extras.return_value = [featurette]

        from services.trailers.trailer import _check_plex_trailer

        result = await _check_plex_trailer(mock_media_plex, mock_profile_plex)

        assert result is False
        mock_update_plex_trailer.assert_called_once_with(
            mock_media_plex.id, False
        )

    @pytest.mark.asyncio
    @patch("services.trailers.trailer.connection_manager.read")
    @patch(
        "services.connections.plex.api_manager.PlexAPI.get_library_item_extras",
        new_callable=AsyncMock,
    )
    @patch("services.trailers.trailer.media_manager.update_plex_trailer")
    async def test_returns_false_when_connection_is_not_plex(
        self,
        mock_update_plex_trailer,
        mock_get_extras,
        mock_read_conn,
        mock_media_plex,
        mock_profile_plex,
    ):
        """Returns False without calling Plex API when connection is not PLEX type."""
        from database.models.connection import ArrType

        mock_conn = MagicMock()
        mock_conn.arr_type = ArrType.RADARR
        mock_read_conn.return_value = mock_conn

        from services.trailers.trailer import _check_plex_trailer

        result = await _check_plex_trailer(mock_media_plex, mock_profile_plex)

        assert result is False
        mock_get_extras.assert_not_called()
        mock_update_plex_trailer.assert_not_called()

    @pytest.mark.asyncio
    @patch("services.trailers.trailer.connection_manager.read")
    @patch("services.trailers.trailer.media_manager.update_plex_trailer")
    async def test_returns_false_gracefully_on_exception(
        self,
        mock_update_plex_trailer,
        mock_read_conn,
        mock_media_plex,
        mock_profile_plex,
    ):
        """Returns False without raising when Plex API call fails."""
        mock_read_conn.side_effect = Exception("DB error")
        from services.trailers.trailer import _check_plex_trailer

        result = await _check_plex_trailer(mock_media_plex, mock_profile_plex)

        assert result is False
        mock_update_plex_trailer.assert_not_called()

    @pytest.mark.asyncio
    @patch("services.trailers.trailer.connection_manager.read")
    @patch(
        "services.connections.plex.api_manager.PlexAPI.get_library_item_extras",
        new_callable=AsyncMock,
    )
    @patch("services.trailers.trailer.media_manager.update_plex_trailer")
    async def test_ignores_local_file_trailers(
        self,
        mock_update_plex_trailer,
        mock_get_extras,
        mock_read_conn,
        mock_media_plex,
        mock_profile_plex,
    ):
        """Returns False when the only trailer extra has a file:// guid (local)."""
        from database.models.connection import ArrType
        from services.connections.plex.models import PlexMediaExtra

        mock_conn = MagicMock()
        mock_conn.arr_type = ArrType.PLEX
        mock_conn.url = "http://plex"
        mock_conn.api_key = "token"
        mock_read_conn.return_value = mock_conn

        local_trailer = PlexMediaExtra(
            subtype="trailer",
            title="My Trailer",
            guid="file:///media/trailers/t.mkv",
        )
        mock_get_extras.return_value = [local_trailer]

        from services.trailers.trailer import _check_plex_trailer

        result = await _check_plex_trailer(mock_media_plex, mock_profile_plex)

        assert result is False
        mock_update_plex_trailer.assert_called_once_with(
            mock_media_plex.id, False
        )

    @pytest.mark.asyncio
    @patch("services.trailers.trailer.connection_manager.read")
    @patch(
        "services.connections.plex.api_manager.PlexAPI.get_library_item_extras",
        new_callable=AsyncMock,
    )
    @patch("services.trailers.trailer.media_manager.update_plex_trailer")
    async def test_resolution_threshold_met_returns_true(
        self,
        mock_update_plex_trailer,
        mock_get_extras,
        mock_read_conn,
        mock_media_plex,
        mock_profile_plex,
    ):
        """Returns True when a remote trailer meets the resolution threshold."""
        from database.models.connection import ArrType
        from services.connections.plex.models import PlexMediaExtra

        mock_conn = MagicMock()
        mock_conn.arr_type = ArrType.PLEX
        mock_conn.url = "http://plex"
        mock_conn.api_key = "token"
        mock_read_conn.return_value = mock_conn

        mock_profile_plex.skip_if_plex_trailer_resolution = 720
        hd_trailer = PlexMediaExtra.model_construct(
            subtype="trailer", guid="iva://remote/123", resolution=1080
        )
        mock_get_extras.return_value = [hd_trailer]

        from services.trailers.trailer import _check_plex_trailer

        result = await _check_plex_trailer(mock_media_plex, mock_profile_plex)

        assert result is True

    @pytest.mark.asyncio
    @patch("services.trailers.trailer.connection_manager.read")
    @patch(
        "services.connections.plex.api_manager.PlexAPI.get_library_item_extras",
        new_callable=AsyncMock,
    )
    @patch("services.trailers.trailer.media_manager.update_plex_trailer")
    async def test_resolution_threshold_not_met_returns_false(
        self,
        mock_update_plex_trailer,
        mock_get_extras,
        mock_read_conn,
        mock_media_plex,
        mock_profile_plex,
    ):
        """Returns False when remote trailer resolution is below the threshold."""
        from database.models.connection import ArrType
        from services.connections.plex.models import PlexMediaExtra

        mock_conn = MagicMock()
        mock_conn.arr_type = ArrType.PLEX
        mock_conn.url = "http://plex"
        mock_conn.api_key = "token"
        mock_read_conn.return_value = mock_conn

        mock_profile_plex.skip_if_plex_trailer_resolution = 1080
        sd_trailer = PlexMediaExtra.model_construct(
            subtype="trailer", guid="iva://remote/456", resolution=480
        )
        mock_get_extras.return_value = [sd_trailer]

        from services.trailers.trailer import _check_plex_trailer

        result = await _check_plex_trailer(mock_media_plex, mock_profile_plex)

        assert result is False


class TestDownloadTrailerPlexSkip:
    """Tests for plex trailer skip in download_trailer."""

    @pytest.mark.asyncio
    @patch(
        "services.trailers.trailer._check_plex_trailer", new_callable=AsyncMock
    )
    async def test_skips_download_when_plex_has_trailer(
        self, mock_check_plex, mock_media, mock_profile
    ):
        """Returns False without downloading when Plex already has a trailer."""
        mock_check_plex.return_value = True
        mock_profile.skip_if_plex_trailer = True

        from services.trailers.trailer import download_trailer

        result = await download_trailer(mock_media, mock_profile)

        assert result is False
        mock_check_plex.assert_called_once_with(mock_media, mock_profile)

    @pytest.mark.asyncio
    @patch(
        "services.trailers.trailer._check_plex_trailer", new_callable=AsyncMock
    )
    @patch("services.trailers.trailer.trailer_search.get_video_id")
    async def test_proceeds_when_plex_has_no_trailer(
        self, mock_get_video_id, mock_check_plex, mock_media, mock_profile
    ):
        """Proceeds to search when Plex has no trailer."""
        mock_check_plex.return_value = False
        mock_get_video_id.return_value = None  # stop after check

        from services.trailers.trailer import download_trailer

        with pytest.raises(Exception):
            await download_trailer(mock_media, mock_profile)

        mock_get_video_id.assert_called_once()


class TestNotifyPlex:
    """A downloaded trailer is a local extra. Plex only attaches it to
    the item after a metadata refresh, so notifying Plex has to scan the
    folder AND refresh the item — verified against a real Plex server."""

    def _media(self, rating_key: str | None = "29546"):
        return MagicMock(
            id=42,
            title="Example Show",
            plex_connection_id=3,
            plex_section_key="8",
            plex_rating_key=rating_key,
            folder_path="/media/tv/Example Show",
        )

    @pytest.mark.asyncio
    @patch("services.trailers.trailer.connection_manager.read")
    @patch(
        "services.connections.plex.connection_manager.PlexConnectionManager"
    )
    async def test_passes_rating_key_for_a_linked_item(
        self, mock_plex_manager_cls, mock_read_conn
    ):
        from database.models.connection import ArrType
        from database.models.event import EventSource
        from services.trailers.trailer import _notify_plex

        mock_read_conn.return_value.arr_type = ArrType.PLEX
        plex_manager = mock_plex_manager_cls.return_value
        plex_manager.trigger_item_scan = AsyncMock(return_value=True)

        await _notify_plex(self._media())

        plex_manager.trigger_item_scan.assert_awaited_once_with(
            media_id=42,
            section_key="8",
            folder_path="/media/tv/Example Show",
            rating_key="29546",
            source=EventSource.SYSTEM,
            source_detail="TrailerDownloaded",
        )

    @pytest.mark.asyncio
    @patch("services.trailers.trailer.connection_manager.read")
    @patch(
        "services.connections.plex.connection_manager.PlexConnectionManager"
    )
    async def test_unlinked_item_still_scans_without_a_rating_key(
        self, mock_plex_manager_cls, mock_read_conn
    ):
        from database.models.connection import ArrType
        from services.trailers.trailer import _notify_plex

        mock_read_conn.return_value.arr_type = ArrType.PLEX
        plex_manager = mock_plex_manager_cls.return_value
        plex_manager.trigger_item_scan = AsyncMock(return_value=True)

        await _notify_plex(self._media(rating_key=None))

        kwargs = plex_manager.trigger_item_scan.await_args.kwargs
        assert kwargs["rating_key"] is None
        assert kwargs["folder_path"] == "/media/tv/Example Show"


class TestDownloadTrailerJobCancel:
    """A job stop inside yt-dlp or ffmpeg must reach the scheduler."""

    @pytest.mark.asyncio
    @patch("services.trailers.trailer.trailer_search.get_video_id")
    @patch("services.trailers.trailer.download_video")
    @patch("services.trailers.trailer.media_manager.update_download_facts")
    @patch("services.trailers.trailer.attempt_manager.clear")
    async def test_cancel_is_not_retried_and_not_swallowed(
        self,
        mock_clear,
        mock_update_facts,
        mock_download,
        mock_get_video_id,
        mock_media,
        mock_profile,
    ):
        from quiv import JobCancelledError

        from services.trailers.inflight import inflight_registry
        from services.trailers.trailer import download_trailer

        # Phase 9 reads the profile's video type before the Plex check.
        mock_profile.video_type = "trailer"
        mock_get_video_id.return_value = "video_id"
        mock_download.side_effect = JobCancelledError("yt-dlp was stopped")

        with pytest.raises(JobCancelledError):
            await download_trailer(mock_media, mock_profile, retry_count=2)

        # No retry: the stop is final, so the resolver ran only once.
        assert mock_get_video_id.call_count == 1
        # Not a failure, not a success: nothing is written.
        mock_update_facts.assert_not_called()
        mock_clear.assert_not_called()
        # The finally block cleared the in-flight entry.
        assert inflight_registry.snapshot() == {}


class TestCancelAfterTheDownload:
    """A stop that lands in ffprobe or the silence pass must not leave the
    downloaded file in the temp folder (Copilot review on #701)."""

    def _run(self, tmp_path, mock_media, mock_profile, raise_in):
        from quiv import JobCancelledError

        from services.trailers import trailer as trailer_module

        downloaded = tmp_path / "1-trailer.mp4"
        downloaded.write_bytes(b"video")
        mock_profile.video_type = "trailer"
        mock_profile.remove_silence = raise_in == "silence"
        verify = (
            MagicMock(side_effect=JobCancelledError("ffprobe was stopped"))
            if raise_in == "verify"
            else MagicMock(return_value=(True, MagicMock()))
        )
        with (
            patch.object(
                trailer_module, "download_video", return_value=str(downloaded)
            ),
            patch.object(
                trailer_module.trailer_file, "verify_download", verify
            ),
            patch.object(
                trailer_module.video_analysis,
                "remove_silence_at_end",
                side_effect=JobCancelledError("ffmpeg was stopped"),
            ),
        ):
            # getattr: a class body mangles the double-underscore name.
            run = getattr(trailer_module, "__download_and_verify_trailer")
            with pytest.raises(JobCancelledError):
                run(mock_media, "video_id", mock_profile)
        return downloaded

    def test_cancel_in_verification_removes_the_file(
        self, tmp_path, mock_media, mock_profile
    ):
        assert not self._run(tmp_path, mock_media, mock_profile, "verify").exists()

    def test_cancel_in_the_silence_pass_removes_the_file(
        self, tmp_path, mock_media, mock_profile
    ):
        assert not self._run(tmp_path, mock_media, mock_profile, "silence").exists()


class TestTrimmedDownloadCleanup:
    """The trimmed copy replaces the download, so the download must not
    stay in the temp folder."""

    def _run(self, tmp_path, mock_media, mock_profile, trimmed):
        from services.trailers import trailer as trailer_module

        downloaded = tmp_path / "1-trailer.mp4"
        downloaded.write_bytes(b"video")
        trimmed_copy = tmp_path / "trimmed_1-trailer.mp4"
        mock_profile.remove_silence = True
        if trimmed:
            trimmed_copy.write_bytes(b"shorter video")
            silence_result = (str(trimmed_copy), True)
        else:
            silence_result = (str(downloaded), False)
        with (
            patch.object(
                trailer_module, "download_video", return_value=str(downloaded)
            ),
            patch.object(
                trailer_module.trailer_file,
                "verify_download",
                return_value=(True, MagicMock()),
            ),
            patch.object(
                trailer_module.video_analysis,
                "remove_silence_at_end",
                return_value=silence_result,
            ),
            patch.object(trailer_module.video_analysis, "get_media_info"),
        ):
            # getattr: a class body mangles the double-underscore name.
            run = getattr(trailer_module, "__download_and_verify_trailer")
            output_file, _ = run(mock_media, "video_id", mock_profile)
        return downloaded, trimmed_copy, output_file

    def test_a_trimmed_download_is_removed(
        self, tmp_path, mock_media, mock_profile
    ):
        downloaded, trimmed_copy, output_file = self._run(
            tmp_path, mock_media, mock_profile, trimmed=True
        )

        assert output_file == str(trimmed_copy)
        assert trimmed_copy.exists()
        assert not downloaded.exists()

    def test_a_download_without_silence_is_kept(
        self, tmp_path, mock_media, mock_profile
    ):
        downloaded, _, output_file = self._run(
            tmp_path, mock_media, mock_profile, trimmed=False
        )

        assert output_file == str(downloaded)
        assert downloaded.exists()


class TestGreenBandInDownload:
    """`Remove Green Band` runs on the download, and the cut copy replaces
    it."""

    def _run(self, tmp_path, mock_media, mock_profile, trimmed):
        from services.trailers import trailer as trailer_module

        downloaded = tmp_path / "1-trailer.mp4"
        downloaded.write_bytes(b"video")
        cut_copy = tmp_path / "noband_1-trailer.mp4"
        mock_profile.remove_green_band = True
        if trimmed:
            cut_copy.write_bytes(b"shorter video")
            band_result = (str(cut_copy), True)
        else:
            band_result = (str(downloaded), False)
        with (
            patch.object(
                trailer_module, "download_video", return_value=str(downloaded)
            ),
            patch.object(
                trailer_module.trailer_file,
                "verify_download",
                return_value=(True, MagicMock()),
            ),
            patch.object(
                trailer_module.video_analysis,
                "remove_green_band",
                return_value=band_result,
            ) as remove,
            patch.object(
                trailer_module.video_analysis, "get_media_info"
            ) as info,
        ):
            # getattr: a class body mangles the double-underscore name.
            run = getattr(trailer_module, "__download_and_verify_trailer")
            output_file, _ = run(mock_media, "video_id", mock_profile)
        return downloaded, cut_copy, output_file, remove, info

    def test_the_cut_copy_replaces_the_download(
        self, tmp_path, mock_media, mock_profile
    ):
        downloaded, cut_copy, output_file, remove, info = self._run(
            tmp_path, mock_media, mock_profile, trimmed=True
        )
        remove.assert_called_once_with(str(downloaded))
        assert output_file == str(cut_copy)
        assert not downloaded.exists()
        # The length changed, so the file is read again.
        info.assert_called_once_with(str(cut_copy))

    def test_a_download_without_the_card_stays(
        self, tmp_path, mock_media, mock_profile
    ):
        downloaded, _, output_file, remove, info = self._run(
            tmp_path, mock_media, mock_profile, trimmed=False
        )
        remove.assert_called_once()
        assert output_file == str(downloaded)
        assert downloaded.exists()
        info.assert_not_called()

    def test_off_by_default(self, tmp_path, mock_media, mock_profile):
        from services.trailers import trailer as trailer_module

        downloaded = tmp_path / "1-trailer.mp4"
        downloaded.write_bytes(b"video")
        with (
            patch.object(
                trailer_module, "download_video", return_value=str(downloaded)
            ),
            patch.object(
                trailer_module.trailer_file,
                "verify_download",
                return_value=(True, MagicMock()),
            ),
            patch.object(
                trailer_module.video_analysis, "remove_green_band"
            ) as remove,
        ):
            run = getattr(trailer_module, "__download_and_verify_trailer")
            run(mock_media, "video_id", mock_profile)
        remove.assert_not_called()

    def test_a_new_profile_has_it_off(self):
        from database.models.trailerprofile import TrailerProfileCreate

        assert (
            TrailerProfileCreate.model_fields["remove_green_band"].default
            is False
        )
