"""Download a trailer for one media item, or for a list of them.

The scheduled hunt for missing trailers lives in
services/trailers/trailers/missing.py. This module is the entry point the
API uses when a user asks for a download.
"""

import threading

from app_logger import ModuleLogger
from config.logging_context import with_logging_context
from config.settings import app_settings
from database.manager import trailerprofile
import database.manager.media as media_manager
from database.models.media import MediaRead
from database.models.trailerprofile import TrailerProfileRead
from database.models.video_type import video_type_label
from services.profiles import check_profile_kind, check_profile_season
from services.trailers.trailer import download_trailer
from services.trailers.trailers.batch import batch_download_task
from services.files.files_handler import FilesHandler
from tasks import scheduler
from exceptions import (
    FolderNotFoundError,
    FolderPathEmptyError,
    ProfileSeasonError,
)

logger = ModuleLogger("TrailerDownloadTasks")


@with_logging_context
async def _download_trailer(
    media: MediaRead,
    profile: TrailerProfileRead,
    retry_count: int,
    video_id: str | None = None,
    season: int | None = None,
    *,
    job_id: str | None = None,
    stop_event: threading.Event | None = None,
) -> None:
    """Run the async task in a separate event loop."""
    await download_trailer(
        media,
        profile,
        retry_count,
        stop_event=stop_event,
        video_id=video_id,
        season=season,
    )
    return


def download_trailer_by_id(
    media_id: int,
    profile_id: int,
    yt_id: str = "",
    season: int | None = None,
) -> str:
    """Download trailer for a media by ID with given profile.
    Schedules a background job to download it. \n
    Args:
        media_id (int): The ID of the media to download the trailer for.
        profile_id (int): The ID of the trailer profile to use.
        yt_id (str, optional): YouTube ID of the trailer. Defaults to "".
        season (int | None, optional): The season, for a per-season
            profile. Defaults to None.
    Returns:
        str: Message indicating the status of the download.
    Raises:
        ItemNotFoundError: If the media or profile is not found.
        FolderPathEmptyError: If the media folder path is empty.
        FolderNotFoundError: If the media folder path does not exist.
    """
    _type = "Media"
    retry_count = 3
    # Check if media with the given ID exists
    media = media_manager.read(media_id)
    _type = "Movie" if media.is_movie else "Series"
    # Check if trailer profile with the given ID exists
    profile = trailerprofile.get_trailerprofile(profile_id)
    check_profile_kind(profile, media)
    check_profile_season(profile, media, season)
    _kind = video_type_label(profile.video_type).lower()
    if season is not None:
        _kind += f" of season {season}"

    logger.info(
        f"Trailarr downloads the {_kind} for '{media.title}'.",
        **logger.media(media_id),
    )

    if not media.folder_path:
        msg = f"{_type} '{media.title}' has no folder path."
        raise FolderPathEmptyError(msg)

    if not FilesHandler.check_folder_exists(media.folder_path):
        raise FolderNotFoundError(folder_path=media.folder_path)

    if yt_id:
        # If yt_id is provided, always use it,
        # disable retries as retries will download a different trailer
        retry_count = 0
    # `Always Search` is applied by the resolver: it skips every known
    # video and searches YouTube.

    # Add Task to scheduler to download trailer
    scheduler.add_task(
        task_name=(
            f"Download {video_type_label(profile.video_type)}"
            f" for {media.title}"
        ),
        func=_download_trailer,
        interval=86400.0,
        delay=1,
        run_once=True,
        args=(media, profile, retry_count, yt_id or None, season),
    )
    msg = (
        f"Trailarr started the {_kind} download in the background for"
        f" {_type}: '{media.title}'"
    )
    if yt_id:
        msg += f" from video {yt_id}"
    msg += "."

    logger.info(msg, **logger.media(media_id))
    return msg


@with_logging_context
async def _batch_download_task(
    media_list: list[MediaRead],
    profile: TrailerProfileRead,
    *,
    job_id: str | None = None,
    stop_event: threading.Event | None = None,
) -> None:
    """Run the async task in a separate event loop."""
    await batch_download_task(media_list, profile, stop_event=stop_event)
    return


def batch_download_trailers(profile_id: int, media_ids: list[int]) -> None:
    """Download trailers for a list of media IDs. \n
    Schedules a background job to download them. \n
    Args:
        profile_id (int): The ID of the trailer profile to use for download.
        media_ids (list[int]): List of media IDs to download trailers for.
    Returns:
        None
    Raises:
        ItemNotFoundError: If the trailer profile with the given ID is not found.
        ProfileSeasonError: If the profile is per-season.
    """
    profile = trailerprofile.get_trailerprofile(profile_id)
    if profile.per_season:
        # A batch has no season to pick. The download task gets each
        # missing season, and the media page downloads one season.
        raise ProfileSeasonError(
            f"The profile '{profile.customfilter.filter_name}' downloads a"
            " video for each season, so a batch cannot use it. Trailarr"
            " downloads the missing seasons on its own. To download one"
            " season now, use the page of the series."
        )
    media_trailer_list: list[MediaRead] = []
    skipped_titles = {
        "invalid_media_id": [],
        "missing_folder_path": [],
        "already_downloaded_with_profile": [],
        "media_not_found": [],
        "profile_for_the_other_kind": [],
    }
    for media_id in media_ids:
        try:
            db_media = media_manager.read(media_id)
        except Exception:
            skipped_titles["invalid_media_id"].append(media_id)
            continue
        # Phase 10: a selection can mix movies and series. The profile
        # takes only the items of its kind.
        if profile.for_movies != db_media.is_movie:
            skipped_titles["profile_for_the_other_kind"].append(
                db_media.title
            )
            continue
        # Phase 2: skip only when THIS profile already has an active download
        # for the media (user picked the profile explicitly — other profiles'
        # downloads are irrelevant here)
        if any(
            d.file_exists and d.profile_id == profile.id
            for d in db_media.downloads
        ):
            skipped_titles["already_downloaded_with_profile"].append(
                db_media.title
            )
            continue
        check_folder = profile.custom_folder == "{media_folder}"
        if check_folder:
            if db_media.folder_path is None:
                skipped_titles["missing_folder_path"].append(db_media.title)
                continue
            if not FilesHandler.check_folder_exists(db_media.folder_path):
                # Batch download from the UI: create the folder when the
                # user turned that on, else skip as before. create_folder
                # refuses when the storage itself is unreachable.
                if not app_settings.create_missing_folders or (
                    not FilesHandler.create_folder(db_media.folder_path)
                ):
                    skipped_titles["missing_folder_path"].append(
                        db_media.title
                    )
                    continue
        if app_settings.wait_for_media:
            if check_folder:
                if not db_media.folder_path:
                    skipped_titles["media_not_found"].append(db_media.title)
                    continue
                if not FilesHandler.check_media_exists(db_media.folder_path):
                    skipped_titles["media_not_found"].append(db_media.title)
                    continue
        media_trailer_list.append(db_media)

    # Log skipped media titles
    for skip_reason in skipped_titles:
        skip_titles = skipped_titles[skip_reason]
        if len(skip_titles) > 0:
            all_titles = ", ".join(skip_titles)
        else:
            all_titles = "None"
        skip_reason = skip_reason.replace("_", " ")
        # logger.debug(f"Skipped {len(skip_titles)} titles - {skip_reason}")
        logger.debug(
            f"Skipped {len(skip_titles)} titles - {skip_reason}: {all_titles}"
        )

    other_kind = skipped_titles["profile_for_the_other_kind"]
    if other_kind:
        kind = "movies" if profile.for_movies else "series"
        logger.info(
            f"Trailarr skipped {len(other_kind)} selected items, because the"
            f" profile '{profile.customfilter.filter_name}' is for {kind}."
        )

    # Return if no media to download
    if not media_trailer_list:
        logger.info(
            "Trailarr has no media item to download the"
            f" {video_type_label(profile.video_type).lower()} for."
            " It skipped every selected item."
        )
        return
    # Add Task to scheduler to download trailers
    scheduler.add_task(
        task_name=(
            f"Batch Download ({video_type_label(profile.video_type)})"
        ),
        func=_batch_download_task,
        interval=86400.0,
        delay=1,
        run_once=True,
        args=(media_trailer_list, profile),
    )
