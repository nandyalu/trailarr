"""A person can ignore a file that the files scan found and that is not a
trailer or extra for Trailarr, for example a special in an `Extras`
folder. The row stays, so the next scan does not add the file again. No
profile claims it, and the "no profile" warning leaves it out."""

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException
from sqlmodel import Session

import database.manager.download as download_manager
import database.manager.media as media_manager
from api.v1.media import ignore_download
from database.engine import write_session
from database.models.connection import ArrType, Connection
from database.models.filter import FilterCondition
from database.models.download import DownloadCreate
from database.models.media import MediaCreate
from exceptions import ItemNotFoundError
from services.filters import _matches_download_filter
from services.satisfaction import evaluate_satisfaction

NOW = datetime.now(timezone.utc)


@write_session
def _make_connection(*, _session: Session = None) -> int:  # type: ignore
    conn = Connection(
        name=f"Ignore-{uuid.uuid4().hex[:8]}",
        arr_type=ArrType.SONARR,
        url="http://localhost:8989",
        api_key="key",
        monitor_new_media=True,
    )
    _session.add(conn)
    _session.commit()
    _session.refresh(conn)
    return conn.id  # type: ignore


def _make_download(media_id: int, profile_id: int = 0) -> DownloadCreate:
    name = f"special-{uuid.uuid4().hex[:6]}.mkv"
    return DownloadCreate(
        media_id=media_id,
        path=f"/tv/Show/Extras/{name}",
        file_name=name,
        file_hash="hash",
        size=400_000_000,
        resolution=1080,
        file_format="mkv",
        video_format="hevc",
        audio_format="aac",
        video_type="other",
        profile_id=profile_id,
        added_at=NOW,
        updated_at=NOW,
    )


@pytest.fixture
def media_id() -> int:
    cid = _make_connection()
    media = media_manager.create(
        MediaCreate(
            connection_id=cid,
            arr_id=1,
            is_movie=False,
            title="Some Show",
            txdb_id=str(uuid.uuid4().int % 10**9),
        )
    )
    return media.id


class TestDatabase:
    def test_a_new_download_is_not_ignored(self, media_id):
        download = download_manager.create(_make_download(media_id))
        assert download.ignored is False

    def test_an_ignored_download_is_not_unattributed(self, media_id):
        download = download_manager.create(_make_download(media_id))
        ids = {d.id for d in download_manager.read_unattributed()}
        assert download.id in ids
        download_manager.set_ignored(download.id, True)
        assert download_manager.read(download.id).ignored is True
        ids = {d.id for d in download_manager.read_unattributed()}
        assert download.id not in ids
        download_manager.set_ignored(download.id, False)
        ids = {d.id for d in download_manager.read_unattributed()}
        assert download.id in ids

    def test_a_download_with_a_profile_cannot_be_ignored(self, media_id):
        download = download_manager.create(
            _make_download(media_id, profile_id=5)
        )
        with pytest.raises(
            ValueError, match="Only a download with no profile"
        ):
            download_manager.set_ignored(download.id, True)
        assert download_manager.read(download.id).ignored is False

    def test_a_missing_download(self):
        with pytest.raises(ItemNotFoundError):
            download_manager.set_ignored(987_654_321, True)

    def test_assigning_a_profile_stops_ignoring(self, media_id):
        download = download_manager.create(_make_download(media_id))
        download_manager.set_ignored(download.id, True)
        download_manager.update_profile_id(download.id, 3)
        assert download_manager.read(download.id).ignored is False

    def test_the_scan_does_not_add_an_ignored_file_again(self, media_id):
        download = download_manager.create(_make_download(media_id))
        download_manager.set_ignored(download.id, True)
        again = _make_download(media_id)
        again.path = download.path
        assert download_manager.create_if_path_untracked(again) is None
        rows = [
            d
            for d in download_manager.read_by_media_id(media_id)
            if d.path == download.path
        ]
        assert [d.id for d in rows] == [download.id]
        assert rows[0].ignored is True

    def test_the_raw_list_has_the_flag(self, media_id):
        download = download_manager.create(_make_download(media_id))
        download_manager.set_ignored(download.id, True)
        rows = {r["id"]: r for r in download_manager.read_all_raw()}
        assert bool(rows[download.id]["ignored"]) is True


def _sat_download(download_id: int, ignored: bool) -> SimpleNamespace:
    return SimpleNamespace(
        id=download_id,
        profile_id=0,
        season_number=None,
        file_exists=True,
        youtube_id="unknownyoutubeid",
        added_at=NOW - timedelta(hours=1),
        video_type="trailer",
        ignored=ignored,
    )


def _sat_profile() -> SimpleNamespace:
    return SimpleNamespace(
        search_youtube=True,
        id=1,
        priority=100,
        upgrade_to_tmdb=False,
        per_season=False,
        language="",
        always_search=False,
        replace_unknown_videos=False,
        video_type="trailer",
    )


class TestSatisfaction:
    def _media(self, downloads):
        return SimpleNamespace(
            language="English", id=1, title="T", downloads=downloads
        )

    def test_an_unattributed_file_is_claimed(self):
        result = evaluate_satisfaction(
            self._media([_sat_download(9, ignored=False)]), [_sat_profile()]
        )
        assert result.claims == [(9, 1)]

    def test_an_ignored_file_is_not_claimed(self):
        result = evaluate_satisfaction(
            self._media([_sat_download(9, ignored=True)]), [_sat_profile()]
        )
        assert result.claims == []
        assert not result.details[0].satisfied


class TestUnknownProfileFilter:
    def _match(self, downloads) -> bool:
        media = SimpleNamespace(downloads=downloads)
        flt = SimpleNamespace(
            filter_by="has_unknown_profile_download",
            filter_condition=FilterCondition.EQUALS,
            filter_value="true",
        )
        return _matches_download_filter(media, flt)

    def test_an_unassigned_file_counts(self):
        assert self._match([_sat_download(1, ignored=False)]) is True

    def test_an_ignored_file_does_not_count(self):
        assert self._match([_sat_download(1, ignored=True)]) is False


class TestEndpoint:
    def _download(self, media_id: int = 42) -> SimpleNamespace:
        return SimpleNamespace(
            id=7, media_id=media_id, file_name="special.mkv"
        )

    @pytest.mark.asyncio
    @pytest.mark.parametrize("ignored", [True, False])
    async def test_sets_the_flag_logs_and_broadcasts(self, ignored):
        with (
            patch(
                "api.v1.media.download_manager.read",
                return_value=self._download(),
            ),
            patch("api.v1.media.download_manager.set_ignored") as set_ignored,
            patch(
                "api.v1.media.websockets.ws_manager.broadcast",
                new=AsyncMock(),
            ) as broadcast,
        ):
            msg = await ignore_download(42, 7, ignored)
        set_ignored.assert_called_once_with(7, ignored)
        broadcast.assert_awaited_once()
        assert broadcast.await_args.kwargs["reload"] == "downloads"
        assert "special.mkv" in msg
        assert ("stopped" in msg) is (not ignored)

    @pytest.mark.asyncio
    async def test_a_download_of_another_media_item(self):
        with (
            patch(
                "api.v1.media.download_manager.read",
                return_value=self._download(media_id=99),
            ),
            patch("api.v1.media.download_manager.set_ignored") as set_ignored,
        ):
            with pytest.raises(HTTPException) as exc:
                await ignore_download(42, 7, True)
        assert exc.value.status_code == 404
        set_ignored.assert_not_called()

    @pytest.mark.asyncio
    async def test_a_download_with_a_profile(self):
        with (
            patch(
                "api.v1.media.download_manager.read",
                return_value=self._download(),
            ),
            patch(
                "api.v1.media.download_manager.set_ignored",
                side_effect=ValueError("A profile owns the download 7."),
            ),
        ):
            with pytest.raises(HTTPException) as exc:
                await ignore_download(42, 7, True)
        assert exc.value.status_code == 409

    @pytest.mark.asyncio
    async def test_a_missing_download(self):
        with patch(
            "api.v1.media.download_manager.read",
            side_effect=ItemNotFoundError("Download", 7),
        ):
            with pytest.raises(HTTPException) as exc:
                await ignore_download(42, 7, True)
        assert exc.value.status_code == 404
