"""Tests for services/profiles.py — profile matching and
download-ownership picking."""

from types import SimpleNamespace

from database.models.filter import FilterCondition, FilterRead
import pytest

from exceptions import ProfileKindError
from services.profiles import (
    can_claim,
    check_profile_kind,
    find_matching_profiles,
    pick_profile_for_download,
)


def make_filter(
    filter_by: str, filter_value: str, filter_id: int = 1
) -> FilterRead:
    return FilterRead(
        id=filter_id,
        customfilter_id=1,
        filter_by=filter_by,
        filter_condition=FilterCondition.EQUALS,
        filter_value=filter_value,
    )


def make_profile(
    profile_id: int,
    priority: int = 100,
    filters: list | None = None,
    for_movies: bool = True,
    video_type: str = "trailer",
) -> SimpleNamespace:
    return SimpleNamespace(
        id=profile_id,
        priority=priority,
        for_movies=for_movies,
        per_season=False,
        video_type=video_type,
        customfilter=SimpleNamespace(
            filter_name=f"Profile {profile_id}",
            filters=filters if filters is not None else [],
        ),
    )


def make_media(
    is_movie: bool = True, has_downloads: bool = False, monitor: bool = False
) -> SimpleNamespace:
    return SimpleNamespace(
        id=1,
        title="Test Movie",
        is_movie=is_movie,
        monitor=monitor,
        downloads=(
            [SimpleNamespace(file_exists=True)] if has_downloads else []
        ),
    )


class TestFindMatchingProfiles:
    def test_empty_filters_match_all(self):
        profiles = [make_profile(1)]
        assert find_matching_profiles(make_media(), profiles) == profiles

    def test_non_matching_filter_excludes_profile(self):
        profiles = [make_profile(1, filters=[make_filter("is_movie", "true")])]
        media = make_media(is_movie=False)
        assert find_matching_profiles(media, profiles) == []

    def test_sorted_by_priority_lower_first(self):
        low = make_profile(1, priority=500)
        high = make_profile(2, priority=10)
        assert find_matching_profiles(make_media(), [low, high]) == [high, low]

    def test_state_filter_blocks_match_by_default(self):
        """A has_downloads=false filter (as shipped in the default profiles)
        excludes media that already has an active download."""
        profiles = [
            make_profile(1, filters=[make_filter("has_downloads", "false")])
        ]
        media = make_media(has_downloads=True)
        assert find_matching_profiles(media, profiles) == []

    def test_ignore_state_filters_skips_has_downloads_condition(self):
        """With ignore_state_filters=True, download-state conditions are
        skipped while media-identity conditions still apply."""
        profiles = [
            make_profile(
                1,
                filters=[
                    make_filter("has_downloads", "false"),
                    make_filter("is_movie", "true", filter_id=2),
                ],
            )
        ]
        movie = make_media(is_movie=True, has_downloads=True)
        series = make_media(is_movie=False, has_downloads=True)
        assert (
            find_matching_profiles(movie, profiles, ignore_state_filters=True)
            == profiles
        )
        assert (
            find_matching_profiles(series, profiles, ignore_state_filters=True)
            == []
        )

    def test_ignore_state_filters_skips_monitor_condition(self):
        profiles = [make_profile(1, filters=[make_filter("monitor", "true")])]
        media = make_media(monitor=False)
        assert find_matching_profiles(media, profiles) == []
        assert (
            find_matching_profiles(media, profiles, ignore_state_filters=True)
            == profiles
        )


class TestPickProfileForDownload:
    def test_picks_highest_priority_matching_profile(self):
        profiles = [
            make_profile(1, priority=500),
            make_profile(2, priority=10),
        ]
        assert pick_profile_for_download(make_media(), profiles, set()) == 2

    def test_skips_profiles_already_owning_a_download(self):
        profiles = [
            make_profile(1, priority=10),
            make_profile(2, priority=500),
        ]
        assert pick_profile_for_download(make_media(), profiles, {(1, None)}) == 2

    def test_returns_zero_when_all_matching_profiles_used(self):
        profiles = [make_profile(1), make_profile(2)]
        assert pick_profile_for_download(make_media(), profiles, {(1, None), (2, None)}) == 0

    def test_returns_zero_when_nothing_matches(self):
        profiles = [make_profile(1, filters=[make_filter("is_movie", "true")])]
        media = make_media(is_movie=False)
        assert pick_profile_for_download(media, profiles, set()) == 0

    def test_ignores_state_filters_when_picking(self):
        """Ownership picking must treat 'has_downloads=false' profiles as
        matching — the download existing is exactly why we're attributing."""
        profiles = [
            make_profile(1, filters=[make_filter("has_downloads", "false")])
        ]
        media = make_media(has_downloads=True)
        assert pick_profile_for_download(media, profiles, set()) == 1


class TestProfileKind:
    """Phase 10: a profile is for movies or for series."""

    def test_a_movie_profile_never_matches_a_series(self):
        movies = make_profile(1, for_movies=True)
        series = make_profile(2, for_movies=False)
        result = find_matching_profiles(make_media(is_movie=False), [movies, series])
        assert [p.id for p in result] == [2]

    def test_a_series_profile_never_matches_a_movie(self):
        movies = make_profile(1, for_movies=True)
        series = make_profile(2, for_movies=False)
        result = find_matching_profiles(make_media(is_movie=True), [movies, series])
        assert [p.id for p in result] == [1]

    def test_the_kind_also_gates_attribution(self):
        series = make_profile(2, for_movies=False)
        assert pick_profile_for_download(make_media(), [series], set()) == 0

    def test_a_picked_profile_of_the_other_kind_is_refused(self):
        with pytest.raises(ProfileKindError) as exc:
            check_profile_kind(make_profile(1), make_media(is_movie=False))
        assert "Pick a profile for series" in str(exc.value)

    def test_a_picked_profile_of_the_same_kind_passes(self):
        check_profile_kind(make_profile(1, for_movies=False), make_media(is_movie=False))


class TestCanClaim:
    """A file goes to a profile of its type; a season file to no show
    profile (Phase 10, refresh note R4)."""

    def test_same_type_and_no_season(self):
        assert can_claim(make_profile(1), "trailer", None)

    def test_another_type(self):
        assert not can_claim(make_profile(1), "featurette", None)

    def test_a_season_file_is_not_a_show_trailer(self):
        assert not can_claim(make_profile(1, for_movies=False), "trailer", 2)

    def test_pick_leaves_a_season_file_alone(self):
        series = make_profile(2, for_movies=False)
        media = make_media(is_movie=False)
        assert pick_profile_for_download(media, [series], set(), season_number=1) == 0
        assert pick_profile_for_download(media, [series], set()) == 2
