"""Season videos from TMDB (Phase 10, step 5).

- The refresh asks TMDB for the season lists of a series only when an
  enabled per-season profile matches it (decision 7).
- A season unit takes the known videos of its season. It searches YouTube
  only with `{season_number}` in the search query; else it waits for TMDB.
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from database.models.media import MediaRead
from database.models.mediavideo import VideoSource
from services.profiles import can_search
from services.satisfaction import evaluate_satisfaction
from services.tmdb.models import TMDBVideo
from services.tmdb.refresh import TMDBRefresher
from services.trailers import trailer_search

PKG = "services.tmdb.refresh"


def _series(season_count: int = 2, is_movie: bool = False):
    media = MagicMock(spec=MediaRead)
    media.id = 1
    media.tmdb_id = 1399
    media.is_movie = is_movie
    media.season_count = season_count
    media.title = "Game of Thrones"
    media.language = "English"
    media.downloads = []
    return media


def _profile(
    per_season: bool = True,
    search_youtube: bool = True,
    search_query: str = "{title} {year} {is_movie} trailer",
    for_movies: bool = False,
):
    return SimpleNamespace(
        id=1,
        priority=1,
        enabled=True,
        for_movies=for_movies,
        per_season=per_season,
        search_youtube=search_youtube,
        search_query=search_query,
        always_search=False,
        language="",
        upgrade_to_tmdb=False,
        replace_unknown_videos=False,
        video_type="trailer",
        customfilter=SimpleNamespace(filter_name="Seasons", filters=[]),
    )


def _video(video_id: str, season: int | None):
    return SimpleNamespace(
        id=hash((video_id, season)) % 1000,
        video_id=video_id,
        source=VideoSource.TMDB,
        season=season,
        video_type="trailer",
        language="en",
        sequence=0,
        official=True,
    )


def _tmdb(key: str):
    return TMDBVideo(
        key=key,
        name="Season Trailer",
        site="YouTube",
        type="Trailer",
        official=True,
        iso_639_1="en",
    )


class TestTheGatedRefresh:
    async def _refresh(self, media, season_profiles):
        api = MagicMock(configured=True)
        api.get_videos = AsyncMock(return_value=[_tmdb("abcdefghijk")])
        with patch(f"{PKG}.video_manager") as manager:
            manager.replace_source_rows.return_value = (1, 0, 0)
            refresher = TMDBRefresher(
                api, languages=[], season_profiles=season_profiles
            )
            count = await refresher.refresh_media(media)
        seasons = [c.kwargs["season"] for c in api.get_videos.await_args_list]
        stored = [
            c.kwargs["season"]
            for c in manager.replace_source_rows.call_args_list
        ]
        rows = manager.replace_source_rows.call_args_list[-1].args[2]
        return count, seasons, stored, rows

    @pytest.mark.asyncio
    async def test_no_per_season_profile_asks_for_the_show_only(self):
        count, seasons, stored, _ = await self._refresh(_series(), [])
        assert seasons == [None]
        assert stored == [None]
        assert count == 1

    @pytest.mark.asyncio
    async def test_a_matching_per_season_profile_asks_for_each_season(self):
        count, seasons, stored, rows = await self._refresh(
            _series(season_count=2), [_profile()]
        )
        assert seasons == [None, 1, 2]
        assert stored == [None, 1, 2]
        assert [r.season for r in rows] == [2]
        assert count == 3

    @pytest.mark.asyncio
    async def test_a_movie_profile_does_not_open_the_gate(self):
        _, seasons, _, _ = await self._refresh(
            _series(), [_profile(for_movies=True)]
        )
        assert seasons == [None]

    @pytest.mark.asyncio
    async def test_a_show_with_no_season_asks_for_the_show_only(self):
        _, seasons, _, _ = await self._refresh(
            _series(season_count=0), [_profile()]
        )
        assert seasons == [None]


class TestCanSearch:
    def test_search_off_never_searches(self):
        assert not can_search(_profile(search_youtube=False), None)

    def test_the_show_unit_searches_with_search_on(self):
        assert can_search(_profile(per_season=False), None)

    def test_a_season_unit_needs_the_season_token(self):
        assert not can_search(_profile(), 2)
        token = _profile(search_query="{title} season {season_number} trailer")
        assert can_search(token, 2)


class TestASeasonUnitWaitsForItsOwnList:
    def _details(self, profile, videos):
        result = evaluate_satisfaction(_series(), [profile], videos)
        return {d.season: d.awaiting_tmdb for d in result.details}

    def test_a_season_with_a_tmdb_video_is_plain_pending(self):
        details = self._details(_profile(), [_video("s1video0001", 1)])
        assert details == {1: False, 2: True}

    def test_a_show_video_does_not_serve_a_season(self):
        details = self._details(_profile(), [_video("showvideo01", None)])
        assert details == {1: True, 2: True}

    def test_the_season_token_makes_every_season_plain_pending(self):
        profile = _profile(search_query="{title} season {season_number}")
        assert self._details(profile, []) == {1: False, 2: False}


class TestTheSearchPath:
    def test_a_season_unit_reads_the_videos_of_its_season(self):
        with (
            patch.object(
                trailer_search.video_manager,
                "read_candidates",
                return_value=[_video("s2video0001", 2)],
            ) as read,
            patch.object(
                trailer_search.attempt_manager, "read_for_media", return_value=[]
            ),
        ):
            video_id = trailer_search.get_video_id(
                _series(), _profile(), season=2
            )
        assert video_id == "s2video0001"
        assert read.call_args.kwargs["season"] == 2

    def test_a_season_unit_without_the_token_does_not_search(self):
        with (
            patch.object(
                trailer_search.video_manager, "read_candidates", return_value=[]
            ),
            patch.object(trailer_search, "search_yt_for_trailer") as search,
        ):
            assert (
                trailer_search.get_video_id(_series(), _profile(), season=2)
                is None
            )
        search.assert_not_called()

    def test_the_search_query_writes_the_season(self):
        media = MediaRead.model_construct(
            title="Game of Thrones",
            year=2011,
            is_movie=False,
            media_filename="",
            language="en",
            tmdb_id=1399,
            tvdb_id=121361,
        )
        profile = _profile(search_query="{title} season {season_number}")
        assert trailer_search.get_search_query(media, profile, season=2) == (
            "ytsearch10: Game of Thrones season 2"
        )
        assert trailer_search.get_search_query(media, profile) == (
            "ytsearch10: Game of Thrones season"
        )

    def test_the_last_tried_video_is_per_unit(self):
        attempts = [
            SimpleNamespace(profile_id=1, unit="default", last_video_id="show"),
            SimpleNamespace(profile_id=1, unit="s02", last_video_id="two"),
        ]
        with patch.object(
            trailer_search.attempt_manager,
            "read_for_media",
            return_value=attempts,
        ):
            assert trailer_search._last_tried_video_id(1, 1, 2) == "two"
            assert trailer_search._last_tried_video_id(1, 1) == "show"
            assert trailer_search._last_tried_video_id(1, 1, 3) is None
