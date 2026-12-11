"""Filling the candidates table from TMDB.

One media item at a time: ask TMDB which videos belong to it, keep the
trailers, and give them to the manager as the TMDB list for that item. A
series that a per-season profile matches also gets the list of each
season (Phase 10). The
manager adds what is new, updates what changed, and removes the TMDB rows
that TMDB no longer offers. Rows of the other sources are not touched.

No key means no call at all, checked once here rather than at every call
(wargame W8). A key that TMDB refuses turns TMDB off for the rest of the
run, so one bad key cannot make a whole task fail (wargame W1).
"""

from app_logger import ModuleLogger
import database.manager.mediavideo as video_manager
import database.manager.trailerprofile as trailerprofile_manager
from config.settings import app_settings
from database.models.media import MediaRead
from database.models.mediavideo import VideoSource
from database.models.trailerprofile import TrailerProfileRead
from services.profiles import find_matching_profiles
from services.tmdb.api_manager import TMDBAPI, TMDBAuthError
from services.tmdb.videos import to_candidates
from utils.languages import resolve_language

logger = ModuleLogger("TMDBRefresh")


class TMDBRefresher:
    """Refreshes the TMDB candidates for one run of a task.

    One instance per run: it holds the client, and with it the cache of
    answers, and it remembers a refused key so that the rest of the run
    makes no more calls.
    """

    def __init__(
        self,
        api: TMDBAPI | None = None,
        languages: list[str] | None = None,
        season_profiles: list[TrailerProfileRead] | None = None,
    ):
        self.api = api or TMDBAPI(app_settings.tmdb_api_key)
        self._disabled = not self.api.configured
        # One media item can match several profiles that each ask for a
        # different language, and the answer is stored once for all of
        # them. So the run asks TMDB for every language any enabled
        # profile wants, in a single call per item.
        self.languages = (
            languages if languages is not None else profile_languages()
        )
        # Phase 10, decision 7: a season list costs one call per season,
        # so Trailarr asks for the season lists of a series only when an
        # enabled per-season profile matches it.
        self.season_profiles = (
            season_profiles
            if season_profiles is not None
            else per_season_profiles()
        )
        # True when a list of the last `refresh_media` call failed. Then
        # the caller does not mark the item fresh, and the next run asks
        # TMDB again instead of in 7 days.
        self.last_refresh_failed = False

    @property
    def enabled(self) -> bool:
        """False when there is no key, or when TMDB refused the key."""
        return not self._disabled

    async def refresh_media(self, media: MediaRead) -> int:
        """Update the TMDB candidates of one media item.

        The list of the movie or the show, and for a series that a
        per-season profile matches, the list of each season from 1 to the
        season count.

        Args:
            media (MediaRead): The media item to refresh.

        Returns:
            int: How many TMDB candidates the media item has now, of
                every type and season. Zero when TMDB is off, the item
                has no TMDB id, or TMDB lists no video for it.
        """
        self.last_refresh_failed = False
        if self._disabled:
            self.last_refresh_failed = True
            return 0
        if not media.tmdb_id:
            # Decision 6: without a TMDB id there is nothing to ask for.
            # The resolver falls back to the other sources.
            logger.debug(
                f"'{media.title}' has no TMDB id, so Trailarr does not ask"
                " TMDB about it."
            )
            return 0
        try:
            tmdb_id = int(media.tmdb_id)
        except (TypeError, ValueError):
            # An id that is not a number stays wrong, so the item is
            # marked fresh like an item with no id.
            logger.warning(
                f"Trailarr does not ask TMDB about '{media.title}', because"
                f" its TMDB id '{media.tmdb_id}' is not a number.",
                **logger.media(media.id),
            )
            return 0
        count = 0
        for season in [None, *self.seasons_to_refresh(media)]:
            if self._disabled:
                self.last_refresh_failed = True
                break
            listed = await self._refresh_list(media, tmdb_id, season)
            if listed is None:
                self.last_refresh_failed = True
            else:
                count += listed
        return count

    def seasons_to_refresh(self, media: MediaRead) -> list[int]:
        """The seasons of a series that a per-season profile matches.

        Args:
            media (MediaRead): The media item.

        Returns:
            list[int]: Seasons 1 to the season count, or an empty list.
        """
        if media.is_movie or not media.season_count:
            return []
        if not find_matching_profiles(media, self.season_profiles):
            return []
        return list(range(1, media.season_count + 1))

    async def _refresh_list(
        self, media: MediaRead, tmdb_id: int, season: int | None
    ) -> int | None:
        """Ask TMDB for one list, the show or one season, and store it.

        Returns:
            int | None: How many candidates the list has. None when TMDB
                did not answer.
        """
        of_what = "" if season is None else f" of season {season}"
        try:
            videos = await self.api.get_videos(
                tmdb_id,
                is_movie=media.is_movie,
                languages=[
                    resolve_language(code, media.language)
                    for code in self.languages
                ],
                season=season,
            )
        except TMDBAuthError as e:
            self._disabled = True
            logger.error(
                f"TMDB refused the API key, so Trailarr stops asking TMDB"
                f" in this run and uses the other sources: {e}"
            )
            return None
        except Exception as e:
            # A failure at TMDB must never stop a download task.
            logger.warning(
                f"Trailarr could not read the TMDB videos{of_what} for"
                f" '{media.title}': {e}",
                **logger.media(media.id),
            )
            return None

        candidates = to_candidates(videos, media.id, season=season)
        # One call for every type: a video that TMDB moves from `Teaser`
        # to `Trailer` changes its row instead of raising on the unique
        # key (Phase 9).
        added, updated, removed = video_manager.replace_source_rows(
            media.id,
            VideoSource.TMDB,
            candidates,
            video_type=None,
            season=season,
        )
        if added or updated or removed:
            logger.info(
                f"Trailarr updated the TMDB videos{of_what} for"
                f" '{media.title}': {added} added, {updated} changed,"
                f" {removed} removed.",
                **logger.media(media.id),
            )
        return len(candidates)


def per_season_profiles() -> list[TrailerProfileRead]:
    """The enabled per-season profiles.

    Returns:
        list[TrailerProfileRead]: The profiles. Empty when none exists, or
            when the profiles cannot be read.
    """
    try:
        profiles = trailerprofile_manager.get_trailerprofiles()
    except Exception as e:
        logger.warning(
            "Trailarr could not read the profiles to see which series need"
            f" the TMDB lists of their seasons: {e}"
        )
        return []
    return [p for p in profiles if p.enabled and p.per_season]


def profile_languages() -> list[str]:
    """The trailer languages that the enabled profiles ask for.

    A profile with no language set takes any language, so it adds nothing
    to the list.
    A profile with the language `original` adds `original`. The refresh
    changes it into the original language of each media item.

    Returns:
        list[str]: The language codes, without repeats.
    """
    try:
        profiles = trailerprofile_manager.get_trailerprofiles()
    except Exception as e:
        logger.warning(
            f"Trailarr could not read the profiles to see which trailer"
            f" languages to ask TMDB for: {e}"
        )
        return []
    wanted = [
        profile.language.strip().lower()
        for profile in profiles
        if profile.enabled and profile.language and profile.language.strip()
    ]
    return list(dict.fromkeys(wanted))
