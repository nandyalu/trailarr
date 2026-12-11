"""When Trailarr forgets the last TMDB refresh of a series (#787 review).

The TMDB answer stays fresh for 7 days. A new season, or a profile that
starts to want seasons, needs the season lists now, not in 7 days.
"""

from datetime import datetime, timezone
import uuid

from sqlmodel import Session

import database.manager.media as media_manager
import database.manager.trailerprofile as profile_manager
from database.engine import write_session
from database.models.connection import ArrType, Connection
from database.models.customfilter import CustomFilterCreate, FilterType
from database.models.filter import FilterCondition, FilterCreate
from database.models.media import MediaCreate
from database.models.trailerprofile import TrailerProfileCreate


@write_session
def _sonarr(*, _session: Session = None) -> int:  # type: ignore
    conn = Connection(
        name=f"Reset-{uuid.uuid4().hex[:8]}",
        arr_type=ArrType.SONARR,
        url="http://server:1234",
        api_key="key",
        monitor_new_media=True,
    )
    _session.add(conn)
    _session.commit()
    _session.refresh(conn)
    return conn.id  # type: ignore[return-value]


def _series(conn_id: int, txdb_id: str, season_count: int) -> MediaCreate:
    return MediaCreate(
        connection_id=conn_id,
        arr_id=7,
        is_movie=False,
        title="Reset Show",
        txdb_id=txdb_id,
        folder_path=f"/reset/{txdb_id}",
        season_count=season_count,
    )


def _refreshed_series(season_count: int = 2):
    conn = _sonarr()
    txdb_id = uuid.uuid4().hex[:12]
    media = media_manager.create_or_update_bulk(
        [_series(conn, txdb_id, season_count)]
    )[0][0]
    media_manager.mark_videos_refreshed(
        media.id, when=datetime.now(timezone.utc)
    )
    return conn, txdb_id, media.id


class TestANewSeason:
    def test_a_higher_season_count_forgets_the_refresh(self):
        conn, txdb_id, media_id = _refreshed_series(2)
        media_manager.create_or_update_bulk([_series(conn, txdb_id, 3)])
        assert media_manager.read(media_id).last_videos_refresh is None

    def test_the_same_season_count_keeps_the_refresh(self):
        conn, txdb_id, media_id = _refreshed_series(2)
        media_manager.create_or_update_bulk([_series(conn, txdb_id, 2)])
        assert media_manager.read(media_id).last_videos_refresh is not None


def _profile(**kw) -> TrailerProfileCreate:
    return TrailerProfileCreate(
        customfilter=CustomFilterCreate(
            filter_name=f"Reset Profile {uuid.uuid4().hex[:6]}",
            filter_type=FilterType.TRAILER,
            filters=[
                FilterCreate(
                    filter_by="txdb_id",
                    filter_condition=FilterCondition.EQUALS,
                    filter_value="reset-scope",
                )
            ],
        ),
        **kw,
    )


class TestAProfileThatStartsToWantSeasons:
    def test_a_new_enabled_per_season_profile_forgets_the_refresh(self):
        _, _, media_id = _refreshed_series()
        profile_manager.create_trailerprofile(
            _profile(for_movies=False, per_season=True, enabled=True)
        )
        assert media_manager.read(media_id).last_videos_refresh is None

    def test_turning_per_season_on_forgets_the_refresh(self):
        profile = profile_manager.create_trailerprofile(
            _profile(for_movies=False, enabled=True)
        )
        _, _, media_id = _refreshed_series()
        profile_manager.update_trailerprofile_setting(
            profile.id, "per_season", True
        )
        assert media_manager.read(media_id).last_videos_refresh is None

    def test_a_disabled_per_season_profile_keeps_the_refresh(self):
        _, _, media_id = _refreshed_series()
        profile_manager.create_trailerprofile(
            _profile(for_movies=False, per_season=True, enabled=False)
        )
        assert media_manager.read(media_id).last_videos_refresh is not None

    def test_another_setting_keeps_the_refresh(self):
        profile = profile_manager.create_trailerprofile(
            _profile(for_movies=False, per_season=True, enabled=True)
        )
        _, _, media_id = _refreshed_series()
        profile_manager.update_trailerprofile_setting(
            profile.id, "video_resolution", 720
        )
        assert media_manager.read(media_id).last_videos_refresh is not None
