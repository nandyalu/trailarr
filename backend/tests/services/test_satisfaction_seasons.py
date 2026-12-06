"""Per-season units (Phase 10, step 4).

A per-season profile wants one video for each season of a series, from
season 1 to the season count. Each season is a unit: it is satisfied, it
waits, and it backs off on its own. A profile that is not per-season has
one unit, and behaves as before.
"""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from database.models.downloadattempt import unit_key
from services.profiles import can_claim
from services.satisfaction import (
    ProfileUnit,
    evaluate_satisfaction,
    unit_seasons,
)
from services.trailers.trailers import missing
from services.trailers.trailers.pending import (
    compute_failing_downloads,
    compute_library_pending,
    compute_media_pending,
)

NOW = datetime.now(timezone.utc)


def _download(
    download_id: int,
    profile_id: int = 0,
    season: int | None = None,
    age_hours: int = 0,
    file_exists: bool = True,
) -> SimpleNamespace:
    return SimpleNamespace(
        id=download_id,
        profile_id=profile_id,
        season_number=season,
        file_exists=file_exists,
        added_at=NOW - timedelta(hours=age_hours),
        video_type="trailer",
        youtube_id="abcdefghijk",
    )


def _profile(
    profile_id: int, per_season: bool = True, priority: int = 100
) -> SimpleNamespace:
    return SimpleNamespace(
        search_youtube=True,
        id=profile_id,
        priority=priority,
        for_movies=False,
        per_season=per_season,
        search_query="{title} season {season_number} trailer",
        always_search=False,
        language="",
        enabled=True,
        upgrade_to_tmdb=False,
        replace_unknown_videos=False,
        video_type="trailer",
        customfilter=SimpleNamespace(
            filter_name=f"Profile {profile_id}", filters=[]
        ),
    )


def _series(
    downloads: list, season_count: int = 3, media_id: int = 1
) -> SimpleNamespace:
    return SimpleNamespace(language="English", 
        id=media_id,
        title=f"Show {media_id}",
        is_movie=False,
        monitor=True,
        season_count=season_count,
        downloads=downloads,
        tmdb_id=1,
        last_videos_refresh=NOW,
    )


def _attempt(
    unit: str, media_id: int = 1, profile_id: int = 1, count: int = 3
) -> SimpleNamespace:
    return SimpleNamespace(
        media_id=media_id,
        profile_id=profile_id,
        unit=unit,
        attempt_count=count,
        last_attempt_at=NOW,
        last_error="boom",
        last_video_id=None,
    )


def _pending_units(result) -> list[tuple[int, int | None]]:
    return [unit.key for unit in result.units]


class TestUnitKey:
    def test_the_one_unit_is_default(self):
        assert unit_key(None) == "default"

    def test_a_season_unit_has_two_digits(self):
        assert unit_key(2) == "s02"
        assert unit_key(12) == "s12"


class TestUnitSeasons:
    def test_a_per_season_profile_wants_each_season(self):
        assert unit_seasons(_profile(1), _series([])) == [1, 2, 3]

    def test_a_show_profile_wants_one_video(self):
        assert unit_seasons(_profile(1, per_season=False), _series([])) == [
            None
        ]

    def test_a_show_with_no_season_has_no_unit(self):
        """W4: a show that has no season yet wants no season video."""
        assert unit_seasons(_profile(1), _series([], season_count=0)) == []

    def test_a_movie_has_one_unit(self):
        movie = SimpleNamespace(is_movie=True, season_count=0)
        assert unit_seasons(_profile(1), movie) == [None]


class TestSeasonSatisfaction:
    def test_each_missing_season_is_pending(self):
        profile = _profile(1)
        result = evaluate_satisfaction(_series([]), [profile])
        assert _pending_units(result) == [(1, 1), (1, 2), (1, 3)]
        # The profile is in `unsatisfied` once, not once per season.
        assert result.unsatisfied == [profile]

    def test_an_owned_season_download_satisfies_only_its_season(self):
        media = _series([_download(10, profile_id=1, season=2)])
        result = evaluate_satisfaction(media, [_profile(1)])
        assert _pending_units(result) == [(1, 1), (1, 3)]
        by_season = {d.season: d for d in result.details}
        assert by_season[2].satisfied_by == 10
        assert by_season[2].via == "own_download"

    def test_all_seasons_owned_means_nothing_pending(self):
        media = _series(
            [_download(10 + n, profile_id=1, season=n) for n in (1, 2, 3)]
        )
        result = evaluate_satisfaction(media, [_profile(1)])
        assert result.units == []
        assert result.unsatisfied == []

    def test_a_show_download_does_not_fill_a_season(self):
        """A download of the profile with no season is not a season
        video, so it satisfies no season unit."""
        media = _series([_download(10, profile_id=1, season=None)])
        result = evaluate_satisfaction(media, [_profile(1)])
        assert _pending_units(result) == [(1, 1), (1, 2), (1, 3)]

    def test_a_new_season_adds_one_unit(self):
        downloads = [
            _download(10 + n, profile_id=1, season=n) for n in (1, 2, 3)
        ]
        result = evaluate_satisfaction(
            _series(downloads, season_count=4), [_profile(1)]
        )
        assert _pending_units(result) == [(1, 4)]

    def test_fewer_seasons_keep_the_old_download(self):
        """A season count that goes down leaves the download of the
        season that went away. It satisfies no unit, and nothing deletes
        it (the rule is pure)."""
        downloads = [
            _download(10 + n, profile_id=1, season=n) for n in (1, 2, 3)
        ]
        media = _series(downloads, season_count=2)
        result = evaluate_satisfaction(media, [_profile(1)])
        assert result.units == []
        assert [d.season for d in result.details] == [1, 2]
        assert len(media.downloads) == 3

    def test_a_deleted_file_makes_its_season_pending_again(self):
        media = _series(
            [
                _download(11, profile_id=1, season=1),
                _download(12, profile_id=1, season=2, file_exists=False),
            ],
            season_count=2,
        )
        result = evaluate_satisfaction(media, [_profile(1)])
        assert _pending_units(result) == [(1, 2)]


class TestSeasonClaims:
    def test_a_season_file_is_claimed_for_its_season(self):
        media = _series([_download(20, season=2)])
        result = evaluate_satisfaction(media, [_profile(1)])
        assert result.claims == [(20, 1)]
        assert _pending_units(result) == [(1, 1), (1, 3)]

    def test_a_show_profile_does_not_claim_a_season_file(self):
        media = _series([_download(20, season=2)])
        result = evaluate_satisfaction(media, [_profile(1, per_season=False)])
        assert result.claims == []
        assert _pending_units(result) == [(1, None)]

    def test_a_per_season_profile_does_not_claim_a_show_file(self):
        media = _series([_download(20, season=None)])
        result = evaluate_satisfaction(media, [_profile(1)])
        assert result.claims == []

    def test_both_kinds_of_profile_claim_their_own_file(self):
        show = _profile(1, per_season=False, priority=1)
        seasons = _profile(2, priority=2)
        media = _series(
            [_download(20, season=None), _download(21, season=1)],
            season_count=1,
        )
        result = evaluate_satisfaction(media, [show, seasons])
        assert sorted(result.claims) == [(20, 1), (21, 2)]
        assert result.units == []

    def test_can_claim(self):
        assert can_claim(_profile(1), "trailer", 2)
        assert not can_claim(_profile(1), "trailer", None)
        assert not can_claim(_profile(1), "featurette", 2)


class TestBackoffPerUnit:
    def test_a_failing_season_does_not_hold_back_the_others(self):
        media = _series([])
        units = [ProfileUnit(_profile(1), n) for n in (1, 2, 3)]
        attempts = {(1, "s02"): _attempt("s02")}
        eligible = missing._filter_backoff_eligible(media, units, attempts)
        assert [u.season for u in eligible] == [1, 3]

    def test_the_default_attempt_does_not_hold_back_a_season(self):
        media = _series([])
        units = [ProfileUnit(_profile(1), 1)]
        attempts = {(1, "default"): _attempt("default")}
        assert missing._filter_backoff_eligible(media, units, attempts) == units


class TestDownloadsToReplace:
    def test_an_upgrade_replaces_only_the_file_of_its_season(self):
        profile = _profile(1)
        profile.upgrade_to_tmdb = True
        downloads = [
            _download(11, profile_id=1, season=1),
            _download(12, profile_id=1, season=2),
        ]
        with patch.object(
            missing.download_manager, "read_by_media_id", return_value=downloads
        ):
            replaced = missing._downloads_to_replace(_series([]), profile, 2)
        assert [d.id for d in replaced] == [12]


class TestPendingPerUnit:
    def _library(self, media, attempts=None):
        with (
            patch(
                "services.trailers.trailers.pending.trailerprofile"
                ".get_trailerprofiles",
                return_value=[_profile(1)],
            ),
            patch(
                "services.trailers.trailers.pending.media_manager"
                ".read_all_generator",
                return_value=iter([media]),
            ),
            patch(
                "services.trailers.trailers.pending.attempt_manager.read_all",
                return_value=attempts or [],
            ),
        ):
            return compute_library_pending()

    def test_the_work_list_has_one_item_per_season(self):
        media = _series([_download(11, profile_id=1, season=1)])
        summary = self._library(media)
        assert [(i.profile_id, i.season, i.reason) for i in summary.items] == [
            (1, 2, "pending"),
            (1, 3, "pending"),
        ]
        assert summary.pending_pairs == 2
        assert summary.total_media == 1

    def test_a_season_that_backs_off_is_counted_on_its_own(self):
        summary = self._library(_series([]), [_attempt("s03")])
        assert [(i.season, i.reason) for i in summary.items] == [
            (1, "pending"),
            (2, "pending"),
            (3, "backoff"),
        ]
        assert summary.backoff_pairs == 1

    def test_the_matrix_row_shows_the_first_pending_season(self):
        media = _series([_download(11, profile_id=1, season=1)])
        view = compute_media_pending(
            media, [_profile(1)], attempts={(1, "s02"): _attempt("s02")}
        )
        (row,) = view.profiles
        assert row.pending is True
        assert row.backing_off is True
        assert row.attempt_count == 3

    def test_the_banner_names_the_failing_season(self):
        with (
            patch(
                "services.trailers.trailers.pending.attempt_manager.read_all",
                return_value=[_attempt("s02")],
            ),
            patch(
                "services.trailers.trailers.pending.trailerprofile"
                ".get_trailerprofiles",
                return_value=[_profile(1)],
            ),
            patch(
                "services.trailers.trailers.pending.media_manager.read",
                return_value=_series([]),
            ),
        ):
            failing = compute_failing_downloads()
        assert [(f.profile_id, f.season) for f in failing] == [(1, 2)]
