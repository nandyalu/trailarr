"""Match a media item to the trailer profiles that want it.

A profile carries a filter. A media item can match several profiles, and
each match is a trailer the profile expects to exist.
"""

from app_logger import ModuleLogger
import database.manager.trailerprofile as trailerprofile_manager
from database.models.media import MediaRead
from database.models.trailerprofile import TrailerProfileRead
from database.models.video_type import DEFAULT_VIDEO_TYPE
from exceptions import ProfileKindError, ProfileSeasonError
from services.filters import matches_filters

logger = ModuleLogger("Profiles")

# The docs section that says how to review a profile that the v0.15.0
# upgrade disabled (Phase 10, R9).
REVIEW_DOCS = (
    "https://nandyalu.github.io/trailarr/user-guide/settings/profiles/"
    "#movie-or-series"
)

# Media fields that change with download state rather than describing which
# media a profile is for. Filters on these fields say "when to download",
# not "which media this profile is for" — so they must be ignored when
# deciding which profile should own a trailer that already exists on disk.
# (Phase 5 removed the stored mirror columns; has_downloads is their
# virtual successor for view filters and is state by definition.)
STATE_FILTER_FIELDS = {"monitor", "has_downloads"}


def find_matching_profiles(
    media: MediaRead,
    profiles: list[TrailerProfileRead],
    ignore_state_filters: bool = False,
) -> list[TrailerProfileRead]:
    """Find all profiles of the kind of a media item (movie or series)
    whose filters match it.\n
    Args:
        media (MediaRead): The media item to match against.
        profiles (list[TrailerProfileRead]): Profiles to consider.
        ignore_state_filters (bool): Skip filter conditions on download-state
            fields (see STATE_FILTER_FIELDS). Use when attributing existing
            downloads to profiles, where those conditions are meaningless.\n
    Returns:
        list[TrailerProfileRead]: Matching profiles sorted by priority
            (lower number = higher priority)."""
    matching_profiles = []
    for profile in profiles:
        # Phase 10: a profile is for movies or for series. This gate is
        # the only one; every caller goes through this function.
        if profile.for_movies != media.is_movie:
            continue
        filters = profile.customfilter.filters
        if ignore_state_filters:
            filters = [
                f for f in filters if f.filter_by not in STATE_FILTER_FIELDS
            ]
        if matches_filters(media, filters):
            matching_profiles.append(profile)

    matching_profiles.sort(key=lambda p: p.priority)
    return matching_profiles


def can_claim(
    profile: TrailerProfileRead,
    video_type: str,
    season_number: int | None = None,
) -> bool:
    """Whether a profile can own a file that no profile owns yet.

    The file must be of the type of the profile (Phase 9, wargame W4).
    A file in a season folder is a season video, so a profile that wants
    one video for the whole show never takes it, and a per-season profile
    takes only such files (Phase 10, refresh note R4). Which season unit
    the file fills is the caller's check.\n
    Args:
        profile (TrailerProfileRead): The profile.
        video_type (str): The type of the file.
        season_number (int | None): The season of the file, or None.\n
    Returns:
        bool: True if the profile can own the file.
    """
    if profile.video_type != video_type:
        return False
    if profile.per_season:
        return season_number is not None
    return season_number is None


def can_search(profile: TrailerProfileRead, season: int | None) -> bool:
    """Whether a unit of the profile may search YouTube.

    `Search YouTube` decides for the one unit of a profile. A search for a
    season unit needs `{season_number}` in the search query: without it,
    the query is the query of the show, and finds the show trailer
    (Phase 10).\n
    Args:
        profile (TrailerProfileRead): The profile.
        season (int | None): The season of the unit, or None.\n
    Returns:
        bool: True if the unit may search.
    """
    if not profile.search_youtube:
        return False
    if season is None:
        return True
    return "{season_number}" in (profile.search_query or "")


def unit_taken(
    profile: TrailerProfileRead,
    season_number: int | None,
    used_units: set[tuple[int, int | None]],
) -> bool:
    """Whether the unit of a file already has a download of the profile.

    A per-season profile has one unit for each season, so a file of
    season 2 is free while the profile owns only a file of season 1. Any
    other profile has one unit, which any download of it fills (Phase 10,
    wargame W6).\n
    Args:
        profile (TrailerProfileRead): The profile.
        season_number (int | None): The season of the file, or None.
        used_units (set[tuple[int, int | None]]): (profile id, season) of
            each active download of the media item.\n
    Returns:
        bool: True if the unit is taken.
    """
    if profile.per_season:
        return (profile.id, season_number) in used_units
    return any(profile_id == profile.id for profile_id, _ in used_units)


def pick_profile_for_download(
    media: MediaRead,
    profiles: list[TrailerProfileRead],
    used_units: set[tuple[int, int | None]],
    video_type: str = DEFAULT_VIDEO_TYPE,
    season_number: int | None = None,
) -> int:
    """Pick the profile that should own a video download found on disk.\n
    Args:
        media (MediaRead): The media item the video belongs to.
        profiles (list[TrailerProfileRead]): All profiles to consider.
        used_units (set[tuple[int, int | None]]): (profile id, season) of
            each active download of this media item (`unit_taken`).
        video_type (str): The type of the file. Only a profile of the same
            type can own it: a featurette never becomes the trailer of a
            trailer profile (Phase 9, wargame W4).
        season_number (int | None): The season of the file (Phase 10).\n
    Returns:
        int: Id of the highest-priority matching profile of that type
            whose unit for the file has no download, or 0 if none is
            available."""
    matching = find_matching_profiles(
        media, profiles, ignore_state_filters=True
    )
    for profile in matching:
        if not can_claim(profile, video_type, season_number):
            continue
        if not unit_taken(profile, season_number, used_units):
            return profile.id
    return 0


def check_profile_season(
    profile: TrailerProfileRead, media: MediaRead, season: int | None
) -> None:
    """Refuse a season that does not suit the profile, for a download or
    a search that a person starts.\n
    Args:
        profile (TrailerProfileRead): The profile the person picked.
        media (MediaRead): The media item.
        season (int | None): The season the person picked, or None.\n
    Raises:
        ProfileSeasonError: If the profile is per-season and the season is
            missing or not a season of the show, or if the profile is not
            per-season and a season is given.
    """
    name = profile.customfilter.filter_name
    if not profile.per_season:
        if season is not None:
            raise ProfileSeasonError(
                f"The profile '{name}' downloads one video for the whole"
                " show. Do not pick a season."
            )
        return
    count = media.season_count or 0
    if season is None or not 1 <= season <= count:
        raise ProfileSeasonError(
            f"The profile '{name}' downloads a video for each season. Pick"
            f" a season of '{media.title}' from 1 to {count}."
        )


def check_profile_kind(
    profile: TrailerProfileRead, media: MediaRead
) -> None:
    """Refuse a profile of the other kind for a media item.

    The task matches by kind in `find_matching_profiles`. This check is
    for the paths where a person picks the profile: a download, a search,
    and assigning a file to a profile.\n
    Args:
        profile (TrailerProfileRead): The profile the person picked.
        media (MediaRead): The media item.\n
    Raises:
        ProfileKindError: If the profile is for the other kind.
    """
    if profile.for_movies == media.is_movie:
        return
    kind = "movies" if profile.for_movies else "series"
    other = "series" if profile.for_movies else "movies"
    raise ProfileKindError(
        f"The profile '{profile.customfilter.filter_name}' is for {kind},"
        f" and '{media.title}' is not. Pick a profile for {other}."
    )


def warn_profiles_need_review() -> None:
    """Log the profiles that still need a review, at each start (R9).

    The v0.15.0 upgrade disables a profile when it cannot tell whether the
    profile is for movies or for series. Until the person sets the kind
    and saves the profile, each start says so, with a link to the docs.
    """
    try:
        profiles = trailerprofile_manager.get_trailerprofiles()
    except Exception as e:
        logger.warning(
            "Trailarr could not read the profiles to find the profiles that"
            f" need a review: {e}"
        )
        return
    names = [p.customfilter.filter_name for p in profiles if p.needs_review]
    if not names:
        return
    logger.warning(
        f"Trailarr disabled {len(names)} profile(s) in the upgrade to"
        " v0.15.0, because it could not tell whether each one is for movies"
        f" or for series: {', '.join(repr(n) for n in names)}. Open each"
        " profile, set its Media Type, and enable it again. See"
        f" {REVIEW_DOCS}."
    )
