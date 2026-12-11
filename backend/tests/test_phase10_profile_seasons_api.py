"""The kind and the season of a profile at the API (Phase 10, step 7).

- A per-season profile is a series profile; Movies turns it off.
- Per-season on turns Search YouTube off, as a non-trailer type does.
- A manual download or search of a per-season profile needs a season of
  the show; any other profile takes none. A batch refuses it.
- The pending matrix lists the seasons of a per-season profile.
"""

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import HTTPException

import database.manager.trailerprofile as profile_manager
from database.models.customfilter import CustomFilterCreate, FilterType
from database.models.filter import FilterCondition, FilterCreate
from database.models.trailerprofile import TrailerProfileCreate
from exceptions import ProfileSeasonError
from services.profiles import check_profile_season
from services.trailers.trailers.pending import compute_media_pending
from tasks.download_trailers import batch_download_trailers


def _create(**kw) -> TrailerProfileCreate:
    # A filter that matches no media, so other tests never pick it up.
    return TrailerProfileCreate(
        customfilter=CustomFilterCreate(
            filter_name=f"Season Profile {uuid.uuid4().hex[:6]}",
            filter_type=FilterType.TRAILER,
            filters=[
                FilterCreate(
                    filter_by="txdb_id",
                    filter_condition=FilterCondition.EQUALS,
                    filter_value="phase10-season-scope",
                )
            ],
        ),
        **kw,
    )


class TestTheKindRules:
    def test_a_movie_profile_cannot_be_per_season(self):
        with pytest.raises(ValueError, match="series profile"):
            profile_manager.create_trailerprofile(
                _create(for_movies=True, per_season=True)
            )

    def test_movies_turns_per_season_off(self):
        profile = profile_manager.create_trailerprofile(
            _create(for_movies=False, per_season=True, search_youtube=False)
        )
        updated = profile_manager.update_trailerprofile_setting(
            profile.id, "for_movies", True
        )
        assert updated.for_movies is True
        assert updated.per_season is False

    def test_per_season_on_turns_the_search_off(self):
        profile = profile_manager.create_trailerprofile(
            _create(for_movies=False, always_search=True)
        )
        assert profile.search_youtube is True
        updated = profile_manager.update_trailerprofile_setting(
            profile.id, "per_season", True
        )
        assert updated.per_season is True
        assert updated.search_youtube is False
        assert updated.always_search is False

    def test_a_new_per_season_profile_starts_without_the_search(self):
        """#787 review: the create path follows the update path."""
        profile = profile_manager.create_trailerprofile(
            _create(for_movies=False, per_season=True)
        )
        assert profile.search_youtube is False
        assert profile.always_search is False

    def test_a_new_per_season_profile_keeps_a_search_it_asks_for(self):
        profile = profile_manager.create_trailerprofile(
            _create(for_movies=False, per_season=True, search_youtube=True)
        )
        assert profile.search_youtube is True

    def test_a_new_profile_never_needs_a_review(self):
        """A copy of a marked profile must not carry the mark."""
        profile = profile_manager.create_trailerprofile(
            _create(needs_review=True)
        )
        assert profile.needs_review is False

    def test_turning_the_profile_on_ends_the_review(self):
        """#787 review: the upgrade sets Movies, and a click on the
        selected Movies radio sends nothing. Turning it on is the review."""
        profile = profile_manager.create_trailerprofile(
            _create(enabled=False)
        )
        profile_manager.update_trailerprofile_setting(
            profile.id, "needs_review", True
        )
        updated = profile_manager.update_trailerprofile_setting(
            profile.id, "enabled", True
        )
        assert updated.enabled is True
        assert updated.needs_review is False

    def test_turning_the_profile_off_keeps_the_review(self):
        profile = profile_manager.create_trailerprofile(_create())
        profile_manager.update_trailerprofile_setting(
            profile.id, "needs_review", True
        )
        updated = profile_manager.update_trailerprofile_setting(
            profile.id, "enabled", False
        )
        assert updated.needs_review is True

    def test_the_search_can_be_turned_on_again(self):
        profile = profile_manager.create_trailerprofile(
            _create(for_movies=False)
        )
        profile_manager.update_trailerprofile_setting(
            profile.id, "per_season", True
        )
        updated = profile_manager.update_trailerprofile_setting(
            profile.id, "search_youtube", True
        )
        assert updated.per_season is True
        assert updated.search_youtube is True

    def test_the_setting_endpoint_takes_the_text_the_ui_sends(self):
        # The options control sends 'true' and 'false' as text. A
        # hand-kept list of boolean fields missed the Phase 10 fields, and
        # SQLite then refused the text 'true'.
        profile = profile_manager.create_trailerprofile(
            _create(for_movies=False)
        )
        updated = profile_manager.update_trailerprofile_setting(
            profile.id, "per_season", "true"
        )
        assert updated.per_season is True
        assert updated.search_youtube is False
        updated = profile_manager.update_trailerprofile_setting(
            profile.id, "for_movies", "true"
        )
        assert updated.for_movies is True
        assert updated.per_season is False
        updated = profile_manager.update_trailerprofile_setting(
            profile.id, "retry_count", "4"
        )
        assert updated.retry_count == 4

    def test_a_full_save_turns_the_search_off_too(self):
        profile = profile_manager.create_trailerprofile(
            _create(for_movies=False)
        )
        update = TrailerProfileCreate.model_validate(
            {**profile.model_dump(), "per_season": True}
        )
        update_data = update.model_dump()
        update_data.pop("search_youtube")
        updated = profile_manager.update_trailerprofile(
            profile.id, TrailerProfileCreate(**update_data)
        )
        assert updated.per_season is True
        assert updated.search_youtube is False


def _profile(per_season: bool):
    return SimpleNamespace(
        per_season=per_season,
        customfilter=SimpleNamespace(filter_name="Seasons"),
    )


class TestCheckProfileSeason:
    MEDIA = SimpleNamespace(
        title="Game of Thrones", season_count=8, is_movie=False
    )

    def test_a_per_season_profile_needs_a_season(self):
        with pytest.raises(ProfileSeasonError, match="from 1 to 8"):
            check_profile_season(_profile(True), self.MEDIA, None)

    def test_the_season_must_be_a_season_of_the_show(self):
        with pytest.raises(ProfileSeasonError):
            check_profile_season(_profile(True), self.MEDIA, 9)
        with pytest.raises(ProfileSeasonError):
            check_profile_season(_profile(True), self.MEDIA, 0)
        check_profile_season(_profile(True), self.MEDIA, 8)

    def test_a_show_profile_takes_no_season(self):
        with pytest.raises(ProfileSeasonError, match="whole show"):
            check_profile_season(_profile(False), self.MEDIA, 2)
        check_profile_season(_profile(False), self.MEDIA, None)

    def test_a_show_with_no_seasons_says_so(self):
        """Low #25: not "from 1 to 0"."""
        media = SimpleNamespace(title="New Show", season_count=0, is_movie=False)
        with pytest.raises(ProfileSeasonError, match="has no seasons yet"):
            check_profile_season(_profile(True), media, 1)

    def test_a_movie_says_movie(self):
        media = SimpleNamespace(title="Inception", season_count=0, is_movie=True)
        with pytest.raises(ProfileSeasonError, match="for the movie"):
            check_profile_season(_profile(False), media, 1)


class TestTheEndpoints:
    def test_a_batch_refuses_a_per_season_profile(self):
        profile = SimpleNamespace(
            per_season=True, customfilter=SimpleNamespace(filter_name="S")
        )
        with patch(
            "tasks.download_trailers.trailerprofile.get_trailerprofile",
            return_value=profile,
        ):
            with pytest.raises(ProfileSeasonError, match="page of the series"):
                batch_download_trailers(1, [1, 2])

    @pytest.mark.asyncio
    async def test_a_season_search_needs_the_token(self):
        from api.v1 import media as media_api

        profile = SimpleNamespace(
            per_season=True,
            for_movies=False,
            search_youtube=True,
            search_query="{title} trailer",
            video_type="trailer",
            customfilter=SimpleNamespace(filter_name="Seasons"),
        )
        media = SimpleNamespace(
            id=4, title="Game of Thrones", is_movie=False, season_count=8
        )
        with (
            patch.object(media_api.media_manager, "read", return_value=media),
            patch.object(
                media_api.trailerprofile,
                "get_trailerprofile",
                return_value=profile,
            ),
            patch.object(
                media_api.trailer_search, "search_yt_for_trailer"
            ) as search,
        ):
            with pytest.raises(HTTPException) as exc:
                await media_api.search_for_trailer(4, 2, season=2)
        assert exc.value.status_code == 409
        assert "{season_number}" in exc.value.detail
        search.assert_not_called()

    def test_the_manual_download_carries_the_season(self):
        from tasks import download_trailers

        profile = SimpleNamespace(
            per_season=True,
            for_movies=False,
            video_type="trailer",
            customfilter=SimpleNamespace(filter_name="Seasons"),
        )
        media = SimpleNamespace(
            id=4,
            title="Game of Thrones",
            is_movie=False,
            season_count=8,
            folder_path="/shows/got",
        )
        with (
            patch.object(
                download_trailers.media_manager, "read", return_value=media
            ),
            patch.object(
                download_trailers.trailerprofile,
                "get_trailerprofile",
                return_value=profile,
            ),
            patch.object(
                download_trailers.FilesHandler,
                "check_folder_exists",
                return_value=True,
            ),
            patch.object(download_trailers.scheduler, "add_task") as add,
        ):
            msg = download_trailers.download_trailer_by_id(4, 2, season=3)
        assert add.call_args.kwargs["args"][-1] == 3
        assert "season 3" in msg


class TestTheMatrixListsTheSeasons:
    def test_each_season_of_a_per_season_profile(self):
        profile = SimpleNamespace(
            id=2,
            priority=1,
            enabled=True,
            for_movies=False,
            per_season=True,
            search_youtube=True,
            search_query="{title} season {season_number}",
            always_search=False,
            language="",
            upgrade_to_tmdb=False,
            replace_unknown_videos=False,
            video_type="trailer",
            customfilter=SimpleNamespace(filter_name="Seasons", filters=[]),
        )
        owned = SimpleNamespace(
            id=11,
            profile_id=2,
            season_number=1,
            file_exists=True,
            added_at=None,
            video_type="trailer",
            youtube_id="abcdefghijk",
        )
        media = SimpleNamespace(language="English", 
            id=4,
            title="Game of Thrones",
            is_movie=False,
            monitor=True,
            season_count=2,
            downloads=[owned],
            tmdb_id=1399,
            last_videos_refresh=None,
        )
        attempt = SimpleNamespace(
            profile_id=2,
            unit="s02",
            attempt_count=1,
            last_attempt_at=datetime.now(timezone.utc),
            last_error="boom",
        )
        view = compute_media_pending(
            media, [profile], attempts={(2, "s02"): attempt}
        )
        (row,) = view.profiles
        assert [(s.season, s.satisfied, s.pending) for s in row.seasons] == [
            (1, True, False),
            (2, False, True),
        ]
        assert row.seasons[0].satisfied_by == 11
        assert row.seasons[1].attempt_count == 1
        assert row.seasons[1].backing_off is True


class TestTheStartupLine:
    """R9: each start names the profiles that still need a review."""

    def test_names_the_profiles_and_links_the_docs(self):
        from services import profiles as profiles_service

        review = SimpleNamespace(
            needs_review=True,
            customfilter=SimpleNamespace(filter_name="My Trailers"),
        )
        done = SimpleNamespace(
            needs_review=False,
            customfilter=SimpleNamespace(filter_name="Movie Trailers"),
        )
        with (
            patch.object(
                profiles_service.trailerprofile_manager,
                "get_trailerprofiles",
                return_value=[review, done],
            ),
            patch.object(profiles_service, "logger") as logger,
        ):
            profiles_service.warn_profiles_need_review()
        message = logger.warning.call_args.args[0]
        assert "'My Trailers'" in message
        assert "Movie Trailers" not in message
        assert message.endswith("#movie-or-series.")

    def test_says_nothing_when_no_profile_needs_a_review(self):
        from services import profiles as profiles_service

        with (
            patch.object(
                profiles_service.trailerprofile_manager,
                "get_trailerprofiles",
                return_value=[],
            ),
            patch.object(profiles_service, "logger") as logger,
        ):
            profiles_service.warn_profiles_need_review()
        logger.warning.assert_not_called()
