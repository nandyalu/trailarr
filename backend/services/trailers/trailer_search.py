"""Find a trailer to download.

A profile can name a YouTube id. Without one, Trailarr searches YouTube
with a query built from the title and the year, and takes the first result
that matches the length the profile asks for.
"""

from functools import partial
import os
import re
from typing import Any

from yt_dlp import YoutubeDL

from app_logger import ModuleLogger
from config.settings import app_settings
import database.manager.downloadattempt as attempt_manager
import database.manager.mediavideo as video_manager
from database.models.downloadattempt import unit_key
from database.models.media import MediaRead
from database.models.video_type import DEFAULT_VIDEO_TYPE, video_type_label
from database.models.mediavideo import MediaVideoCreate, VideoSource
from database.models.helpers import language_names
from database.models.trailerprofile import TrailerProfileRead
from services.profiles import can_search
from services.trailers import resolver
from services.trailers.cli import cli_to_api

logger = ModuleLogger("TrailersDownloader")


def __replace_media_options(
    query: str,
    media: MediaRead,
    season: int | None = None,
) -> str:
    if not query or not media:
        return query
    # Convert media object to dictionary for formatting
    format_opts = media.model_dump()
    format_opts["is_movie"] = "movie" if media.is_movie else "series"
    # A missing TMDB or TVDB id writes nothing, not 'None'.
    for key in ("tmdb_id", "tvdb_id"):
        format_opts[key] = format_opts.get(key) or ""
    # Remove year from search query if 0
    format_opts["year"] = "" if media.year == 0 else media.year
    # The season of a season unit. A unit with no season writes nothing.
    format_opts["season_number"] = "" if season is None else season
    # Replace the media filename with the filename without extension
    _filename_wo_ext, _ = os.path.splitext(media.media_filename)
    format_opts["media_filename"] = _filename_wo_ext
    # Replace language code with language name
    format_opts["language"] = language_names.get(
        media.language, media.language
    )
    # Replacing supplied options in query
    _query = query.format(**format_opts)
    # Remove extra spaces and trailing spaces
    _query = re.sub(r"\s+", " ", _query).strip()
    return _query


def __has_all_words(words: list[str], title: str) -> bool:
    """Check if the title contains all of the words in the list."""
    for word in words:
        if not word.strip():
            continue
        if "||" in word:
            subwords = word.split("||")
            if not __has_any_words(subwords, title):
                return False
        elif word.lower().strip() not in title.lower():
            return False
    return True


def __has_any_words(words: list[str], title: str) -> bool:
    """Check if the title contains any of the words in the list."""
    for word in words:
        if not word.strip():
            if len(words) == 1:
                return True
            continue
        if "&&" in word:
            subwords = word.split("&&")
            if __has_all_words(subwords, title):
                return True
        elif word.lower().strip() in title.lower():
            return True
    return False


def __has_included_words(include_words: str, title: str) -> bool:
    """Check if the title contains all of the included words."""
    if not include_words:
        return True
    # Split and filter out empty/whitespace-only words
    include_list = [w.strip() for w in include_words.split(",") if w.strip()]
    if not include_list:
        return True
    return __has_all_words(include_list, title)


def __has_excluded_words(exclude_words: str, title: str) -> bool:
    """Check if the title contains any of the excluded words."""
    if not exclude_words:
        return False
    # Split and filter out empty/whitespace-only words
    exclude_list = [w.strip() for w in exclude_words.split(",") if w.strip()]
    if not exclude_list:
        return False
    return __has_any_words(exclude_list, title)


def __is_allowed_uploader(info: dict, uploader_ids: str, id: str) -> bool:
    """Return True if the video uploader matches the allowed list, or the list is empty."""
    allowed = [u.strip() for u in uploader_ids.split(",") if u.strip()]
    if not allowed:
        return True
    video_uploader_id = str(info.get("uploader_id", ""))
    video_channel_id = str(info.get("channel_id", ""))
    if not any(u in (video_uploader_id, video_channel_id) for u in allowed):
        logger.debug(f"Skipping video from non-allowed uploader: {id}")
        return False
    return True


def _yt_search_filter(
    info: dict,
    *,
    incomplete,
    media: MediaRead,
    profile: TrailerProfileRead,
    exclude: list[str] | None,
    season: int | None = None,
):
    """Filter for videos shorter than 10 minutes and not a review."""
    id = info.get("id")
    if not id:
        return None
    if not exclude:
        exclude = []
    if id in exclude:
        logger.debug(f"Skipping video in excluded list: {id}")
        return "Video in excluded list"
    # Live/upcoming streams have no bounded duration and would download
    # until the subprocess timeout kills them (#626)
    if info.get("is_live") or info.get("live_status") in (
        "is_live",
        "is_upcoming",
    ):
        logger.debug(f"Skipping live/upcoming video: {id}")
        return "The video is a livestream or premiere"
    duration = int(info.get("duration") or 0)
    if not duration:
        # A trailer always has a known, bounded duration
        logger.debug(f"Skipping video with unknown duration: {id}")
        return "The video duration is unknown"
    min_duration = profile.min_duration
    if duration < min_duration:
        logger.debug(f"Skipping short video (<{min_duration}): {id}")
        return f"The video is shorter than {min_duration} seconds"
    max_duration = profile.max_duration
    if duration > max_duration:
        logger.debug(f"Skipping long video (>{max_duration}): {id}")
        return f"The video is longer than {max_duration} seconds"
    # Shorts URLs contain /shorts/ — these are vertical videos
    url = str(info.get("url", ""))
    if "/shorts/" in url:
        logger.debug(f"Skipping vertical (Shorts) video: {id}")
        return "The video is a vertical (Shorts) video"
    if not __is_allowed_uploader(info, profile.uploader_ids, id):
        return "The video uploader is not in the allowed list"
    title = str(info.get("title", ""))
    if "review" in title.lower():
        logger.debug(f"Skipping review video: {id}")
        return "The video is a review"
    # Check if the title contains all of the included words
    _include_words = __replace_media_options(
        profile.include_words, media, season
    )
    if not __has_included_words(_include_words, title):
        logger.debug(f"Skipping video missing included words: {id}")
        return "The video does not contain all of the included words"
    # Filter out videos with excluded words
    _exclude_words = __replace_media_options(
        profile.exclude_words, media, season
    )
    if __has_excluded_words(_exclude_words, title):
        logger.debug(f"Skipping video containing excluded words: {id}")
        return "The video contains an excluded word"


def get_search_query(
    media: MediaRead,
    profile: TrailerProfileRead,
    search_length: int = 10,
    season: int | None = None,
) -> str:
    # Construct search query with keywords for 5 search results
    search_query = __replace_media_options(
        profile.search_query, media, season
    )
    # Add ytsearch5: prefix to search query
    if search_length < 10:
        search_length = 10
    search_query = f"ytsearch{search_length}: {search_query}"
    # # Append "trailer" to search query if not already present
    # if "trailer" not in search_query:
    #     search_query += " trailer"
    return search_query


def add_extra_options(
    current_options: dict[str, Any], addl_options: str
) -> None:
    """Parse extra options from a string and update them in dictionary. \n
    Existing values in `current_options` are ignored. \n
        **Updates the `current_options` in place!**
    Args:
        current_options (dict[str, Any]): Dictionary containing current options.
        addl_options (str): String containing additional cli options to add.
    Returns:
        None: The function updates the current_options dictionary in place. \n
    """
    if not current_options:
        return
    # Convert CLI Options to YT-DLP Options Dictionary
    extra_options = cli_to_api(addl_options.split(), cli_defaults=False)
    # Add options that are not already in the current options
    for key, value in extra_options.items():
        if key in current_options:
            logger.warning(
                f"The trailer profile sets the yt-dlp option '{key}', which"
                " Trailarr controls. Trailarr keeps its own value."
            )
        else:
            current_options[key] = value
    return


def search_yt_for_trailer(
    media: MediaRead,
    profile: TrailerProfileRead,
    exclude: list[str] | None = None,
    search_length: int = 10,
    season: int | None = None,
) -> str | None:
    """Search for trailer on youtube. \n
    Args:
        media (MediaRead): MediaRead object.
        profile (TrailerProfileRead): The trailer profile to use.
        exclude (list[str], Optional): List of video ids to exclude. \n
    Returns:
        str | None: Youtube video id / None if not found."""
    kind = video_type_label(profile.video_type).lower()
    logger.debug(
        f"Trailarr searches YouTube for the {kind} for '{media.title}'."
    )
    # Set options
    # The include and exclude words can name {season_number} too.
    filter_func = partial(
        _yt_search_filter,
        media=media,
        profile=profile,
        exclude=exclude,
        season=season,
    )
    options = {
        "format": "bv*+ba/b",
        "match_filter": filter_func,
        "noplaylist": True,
        "extract_flat": "discard_in_playlist",
        "fragment_retries": 10,
        "noprogress": True,
        "no_warnings": app_settings.log_level != "DEBUG",
        "quiet": app_settings.log_level != "DEBUG",
        "verbose": app_settings.log_level == "DEBUG",
    }
    # Add Cookie if provided
    if app_settings.yt_cookies_path:
        logger.debug(f"Using cookies file: {app_settings.yt_cookies_path}")
        options["cookiefile"] = f"{app_settings.yt_cookies_path}"
    # Add extra options from profile if provided
    if profile.ytdlp_extra_options:
        logger.debug(f"Using extra options: {profile.ytdlp_extra_options}")
        add_extra_options(options, profile.ytdlp_extra_options)
    # Get Search Query
    search_query = get_search_query(media, profile, search_length, season)
    logger.debug(f"Using Search query: {search_query}")
    # Search for video
    with YoutubeDL(options) as ydl:  # type: ignore
        search_results = ydl.extract_info(
            search_query, download=False, process=True
        )
    # Parse results
    if (
        not search_results
        or not isinstance(search_results, dict)
        or "entries" not in search_results
    ):
        return None
    # Return the first search result video id that matches the criteria
    if not exclude:
        exclude = []
    for result in search_results["entries"]:  # type: ignore
        # Skip if video id is in exclude list
        if result["id"] in exclude:
            logger.debug(f"Skipping excluded video: {result['id']}")
            continue
        logger.debug(
            f"Trailarr found the {kind} for '{media.title}':"
            f" {result['id']}."
        )
        return str(result["id"])


def get_video_id(
    media: MediaRead,
    profile: TrailerProfileRead,
    exclude: list[str] | None = None,
    search_length: int = 10,
    *,
    upgrade_only: bool = False,
    season: int | None = None,
) -> str | None:
    """Get youtube video id for the media object. \n
    Search for trailer on youtube if not found. \n
    Args:
        media (MediaRead): Media object.
        profile (TrailerProfileRead): The trailer profile to use.
        exclude (list[str], Optional=None): List of video ids to exclude.
        search_length (int, Optional=10): Number of search results to return.
        upgrade_only (bool, Optional=False): Take only a video that
            `Upgrade To TMDB` accepts, and never search.
        season (int | None, Optional=None): The season of the unit. The
            known videos of that season are the candidates (Phase 10).
    Returns:
        str|None: Youtube video id / None if not found."""
    # Phase 8: the candidates table is the source of the answer. It holds
    # the video the user chose, the trailers TMDB lists, and the id that
    # Radarr or Sonarr gave — in that order. A search runs only when the
    # table offers nothing that this profile can use.
    video_id = _video_id_from_candidates(
        media, profile, exclude, upgrade_only=upgrade_only, season=season
    )
    if video_id:
        return video_id
    if upgrade_only:
        # An upgrade replaces a trailer with a TMDB trailer. A search result
        # is not one, so the next run would replace it again, and again.
        return None
    if profile.search_youtube and not can_search(profile, season):
        # The query of the show finds the show trailer, not the video of
        # one season (Phase 10).
        logger.info(
            f"No known video of season {season} of '{media.title}' suits"
            f" the profile '{profile.customfilter.filter_name}'. Its search"
            " query has no {season_number}, so Trailarr does not search,"
            " and waits for TMDB.",
            **logger.media(media.id),
        )
        return None
    if not profile.search_youtube:
        # Search YouTube is off: the profile takes known videos only, and
        # waits for TMDB to list a video it can use. This is the default
        # for a profile of another type than Trailer (Phase 9, decision
        # 5 as amended): a search finds trailers, and nothing says that a
        # result is a featurette.
        logger.info(
            f"No known {video_type_label(profile.video_type).lower()} of"
            f" '{media.title}' suits the profile"
            f" '{profile.customfilter.filter_name}', and Search YouTube is"
            " off for it. Trailarr waits for TMDB.",
            **logger.media(media.id),
        )
        return None
    # Search for trailer on youtube, until a max of 30 search results
    video_id = search_yt_for_trailer(
        media, profile, exclude, search_length=search_length, season=season
    )
    if video_id:
        # Remember what the search found, so the next run does not have to
        # search again. The row belongs to the SEARCH source, so a profile
        # with `Always Search` on will skip it.
        _remember_search_result(
            media, video_id, video_type=profile.video_type, season=season
        )
    if not video_id:
        kind = video_type_label(profile.video_type).lower()
        if search_length >= 30:
            logger.warning(
                f"Trailarr found no {kind} for '{media.title}' with the"
                f" profile '{profile.customfilter.filter_name}'.",
                **logger.media(media.id),
            )
            return None
        logger.debug(
            f"Trailarr found no {kind} for '{media.title}' with the profile"
            f" '{profile.customfilter.filter_name}'. It searches again and"
            " reads more results."
        )
        video_id = get_video_id(
            media,
            profile,
            exclude,
            search_length=search_length + 10,
            season=season,
        )
    return video_id


def _video_id_from_candidates(
    media: MediaRead,
    profile: TrailerProfileRead,
    exclude: list[str] | None,
    *,
    upgrade_only: bool = False,
    season: int | None = None,
) -> str | None:
    """Take the best candidate from the table, if there is one."""
    try:
        # Everything Trailarr knows for this item, in source order. The
        # language rule belongs to the resolver, which applies it once —
        # and reading the unfiltered list is what lets the log below say
        # "I know four videos, none of them Italian" instead of "I know
        # nothing".
        candidates = video_manager.read_candidates(
            media.id, video_type=profile.video_type, season=season
        )
    except Exception as e:
        # The table is an optimisation over searching. If reading it fails,
        # a search still finds a trailer.
        logger.warning(
            f"Trailarr could not read the known videos for '{media.title}',"
            f" and searches instead: {e}"
        )
        return None
    last_tried = _last_tried_video_id(media.id, profile.id, season)
    if upgrade_only:
        chosen = resolver.upgrade_targets(
            candidates,
            profile,
            exclude=exclude,
            last_tried=last_tried,
            media_language=media.language,
        )
        if not chosen:
            logger.info(
                f"Trailarr has no other TMDB"
                f" {video_type_label(profile.video_type).lower()} to try for"
                f" '{media.title}'.",
                **logger.media(media.id),
            )
            return None
    else:
        chosen = resolver.choose_candidates(
            candidates,
            profile,
            exclude=exclude,
            last_tried=last_tried,
            media_language=media.language,
        )
    if not chosen:
        _say_why_it_searches(media, profile, candidates)
        return None
    best = chosen[0]
    logger.info(
        resolver.describe_choice(media, best), **logger.media(media.id)
    )
    return best.video_id


def _last_tried_video_id(
    media_id: int, profile_id: int, season: int | None = None
) -> str | None:
    """The candidate the last attempt of this unit used, if any."""
    try:
        attempts = attempt_manager.read_for_media(media_id)
    except Exception:
        return None
    unit = unit_key(season)
    for attempt in attempts:
        if attempt.profile_id == profile_id and attempt.unit == unit:
            return attempt.last_video_id
    return None


def _remember_search_result(
    media: MediaRead,
    video_id: str,
    video_type: str = DEFAULT_VIDEO_TYPE,
    season: int | None = None,
) -> None:
    """Write back what the search found, as a SEARCH candidate.

    The row takes the type of the profile that searched, so the profile
    reads its own result back on the next run, and a trailer profile
    never takes a featurette that another profile found. The SEARCH
    source keeps one row per type: a featurette result replaces the
    featurette result, and leaves the trailer result alone.
    """
    try:
        video_manager.replace_source_rows(
            media.id,
            VideoSource.SEARCH,
            [
                MediaVideoCreate(
                    media_id=media.id,
                    video_id=video_id,
                    source=VideoSource.SEARCH,
                    season=season,
                    video_type=video_type,
                    sequence=0,
                    name="",
                    official=False,
                )
            ],
            video_type=video_type,
            season=season,
        )
    except Exception as e:
        logger.warning(
            f"Trailarr found the {video_type_label(video_type).lower()} for"
            f" '{media.title}' but could not store it as a known video:"
            f" {e}",
            **logger.media(media.id),
        )


def _say_why_it_searches(
    media: MediaRead,
    profile: TrailerProfileRead,
    candidates: list,
) -> None:
    """Log the reason no known video was used, before a search runs.

    A user who asks for a trailer in their language and gets a search
    result should be able to see that Trailarr looked and found nothing,
    rather than guess whether the setting works at all.
    """
    name = profile.customfilter.filter_name
    if profile.always_search:
        logger.debug(
            f"The profile '{name}' always searches, so Trailarr searches"
            f" YouTube for '{media.title}'."
        )
        return
    wanted = resolver.effective_language(profile, media.language)
    if wanted and candidates:
        have = sorted({c.language or "unknown" for c in candidates})
        logger.info(
            f"Trailarr knows {len(candidates)} video(s) for '{media.title}'"
            f" but none in the language '{wanted}' that the profile"
            f" '{name}' asks for (found: {', '.join(have)}). Trailarr"
            " searches YouTube instead.",
            **logger.media(media.id),
        )
        return
    logger.debug(
        f"Trailarr knows no video for '{media.title}' that the profile"
        f" '{name}' can use, so it searches YouTube."
    )
