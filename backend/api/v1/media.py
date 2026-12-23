"""The media list and one media item: its files, downloads and trailers."""

from fastapi import APIRouter, HTTPException, status

from api.v1 import websockets
from api.v1 import errors
from api.v1.models import (
    BatchUpdate,
    ErrorResponse,
    InflightDownload,
    SearchMedia,
)
from app_logger import ModuleLogger
from database.manager import trailerprofile
import database.manager.download as download_manager
import database.manager.event as event_manager
import database.manager.filefolderinfo as files_manager
import database.manager.media as media_manager
import database.manager.tag as tag_manager
from services import media as media_service
from services.profiles import (
    can_search,
    check_profile_kind,
    check_profile_season,
)
from database.models.mediavideo import MediaVideoRead
from database.models.event import EventSource
from database.models.filefolderinfo import FileFolderInfoRead
from database.models.download import DownloadRead
from database.models.media import MediaRead
from database.models.video_type import video_type_label
from services.trailers import trailer_search
from services.trailers.inflight import inflight_registry
from services.trailers.trailers import utils as trailer_utils
from services.trailers.trailers.pending import (
    FailingDownload,
    MediaPendingView,
    PendingSummary,
    UnmonitoredUpgrades,
    compute_failing_downloads,
    compute_library_pending,
    compute_media_pending,
    compute_unmonitored_upgrades,
)
from tasks.files_scan import scan_media_folder
from tasks.download_trailers import (
    batch_download_trailers,
    download_trailer_by_id,
)
from exceptions import (
    FolderNotFoundError,
    FolderPathEmptyError,
    ItemNotFoundError,
    ProfileKindError,
    ProfileSeasonError,
    VideoListedByTmdbError,
)

logger = ModuleLogger("MediaAPI")

media_router = APIRouter(prefix="/media", tags=["Media"])


@media_router.get("/all", deprecated=True)
async def get_all_media(
    movies_only: bool | None = None,
    filter_by: str | None = "all",
    sort_by: str | None = None,
    sort_asc: bool = True,
) -> list[MediaRead]:
    """Get all media from the database. \n
    Optionally apply filters and sorting.
    ## Warning:
        🚨Deprecated, use `/all_raw` instead.🚨\n
    Args:
        movies_only (bool, Optional=None): Flag to get only movies.
            - If `True`, it will return only `movies`.
            - If `False`, it will return only `series`.
            - If `None`, it will return all media items.
        filter_by (str, Optional=`all`): Filter the media items by a \
            column value. Available filters
            - all
            - downloaded
            - monitored
            - missing
            - unmonitored
        sort_by (str, Optional=None): Sort the media items by `title`, `year`, \
            `added_at`, or `updated_at`.
        sort_asc (bool, Optional=True): Flag to sort in ascending order.
    Returns:
        list[MediaRead]: List of media objects.
    """
    media = media_manager.read_all(
        movies_only=movies_only,
        filter_by=filter_by,
        sort_by=sort_by,
        sort_asc=sort_asc,
    )
    return media


@media_router.get("/all_raw")
async def get_all_media_raw() -> list[dict]:
    """Get all media from the database as raw JSON objects. \n
    The raw media objects include all columns but doesn't have any related
    objects (downloads, files, etc.) included or validated. \n
    Returns:
        list[dict]: List of media objects as JSON. \n
    """
    media_raw = media_manager.read_all_raw()
    return media_raw


@media_router.get("/downloading")
async def get_downloading() -> list[InflightDownload]:
    """Get the media items with a trailer download currently in flight. \n
    Runtime state from the in-memory registry — pushed over the websocket
    with `reload="downloading"` whenever it changes. \n
    A download that waits for another download to finish has
    `queued=True` (H27). \n
    Returns:
        list[InflightDownload]: In-flight (media_id, profile_id) pairs. \n
    """
    downloading, queued = inflight_registry.snapshot_all()
    return [
        InflightDownload(media_id=media_id, profile_id=profile_id)
        for media_id, profile_id in downloading.items()
    ] + [
        InflightDownload(media_id=media_id, profile_id=profile_id, queued=True)
        for media_id, profile_id in queued.items()
        if media_id not in downloading
    ]


@media_router.get("/pending")
async def get_library_pending(
    limit: int = 100, offset: int = 0
) -> PendingSummary:
    """Library-wide pending downloads — the download task's work list. \n
    For every monitored media item and enabled matching profile that has no
    active download of its own: whether it would download now ("pending") or
    is waiting out failure backoff ("backoff"). Computed with the exact
    satisfaction rule the download task uses; performs no writes. \n
    Args:
        limit (int, Optional=100): Max items to return (1-1000).
        offset (int, Optional=0): Offset into the item list. \n
    Returns:
        PendingSummary: Counts plus the paginated (media, profile) list. \n
    """
    return compute_library_pending(limit=limit, offset=offset)


@media_router.get("/failing")
async def get_failing_downloads() -> list[FailingDownload]:
    """The downloads that keep failing. \n
    Every monitored media item and enabled matching profile whose download
    failed on two task runs or more, and that the download task would still
    act on. The library page shows them in a banner with a quick filter, so
    the items to fix are easy to find. Computed with the exact satisfaction
    rule the download task uses; performs no writes. \n
    Returns:
        list[FailingDownload]: One row per (media, profile) pair, by title. \n
    """
    return compute_failing_downloads()


@media_router.get("/unmonitored_upgrades")
async def get_unmonitored_upgrades() -> UnmonitoredUpgrades:
    """The unmonitored media items that the TMDB upgrade skips. \n
    Each item has a trailer, and an enabled profile with `Upgrade To TMDB
    Trailer` matches it. The profile replaces the trailer, or Trailarr
    never asked TMDB about the item. The download task skips an
    unmonitored item, so the upgrade never reaches these. The library page
    shows them in a banner, and the user decides whether to monitor them.
    Performs no writes. \n
    Returns:
        UnmonitoredUpgrades: The media ids, and how many of them also get
            a new download for another profile when monitored. \n
    """
    return compute_unmonitored_upgrades()


@media_router.get("/downloads_raw")
async def get_all_downloads_raw() -> list[dict]:
    """Get all downloads from the database as raw JSON objects. \n
    The raw download objects include all columns but doesn't have any related
    media objects included or validated. \n
    Returns:
        list[dict]: List of download objects as JSON. \n
    """
    downloads_raw = download_manager.read_all_raw()
    return downloads_raw


@media_router.get("/", deprecated=True)
async def get_recent_media(
    limit: int = 30, offset: int = 0, movies_only: bool | None = None
) -> list[MediaRead]:
    """Get recent media from the database. \n
    ## Warning:
        🚨Deprecated, use `/all_raw` instead.🚨
    Args:
        limit (int, Optional=30): Number of items to return.
        offset (int, Optional=0): Number of items to skip.
        movies_only (bool, Optional=None):
            Flag to get only movies.
            - If `True`, it will return only `movies`.
            - If `False`, it will return only `series`.
            - If `None`, it will return all media items. \n
    Returns:
    - list[MediaRead]: List of media objects.
    """
    media = media_manager.read_recent(limit, offset, movies_only=movies_only)
    return media


@media_router.get("/updated", deprecated=True)
async def get_updated_after(seconds: int) -> list[MediaRead]:
    """Get media updated after a certain datetime.
    ## Warning:
        🚨Deprecated, use `/all_raw` instead.🚨
    Args:
        seconds (int): Seconds since epoch to filter media.
    Returns:
        list[MediaRead]: List of media objects.
    """
    media = media_manager.read_updated_after(seconds)
    return media


@media_router.get("/downloaded", deprecated=True)
async def get_recently_downloaded(
    limit: int = 30, offset: int = 0
) -> list[MediaRead]:
    """Get recently downloaded media from the database.
    ## Warning:
        🚨Deprecated, use `/all_raw` instead.🚨
    Args:
        limit (int, Optional=30): Number of items to return.
        offset (int, Optional=0): Number of items to skip.
    Returns:
        list[MediaRead]: List of media objects.
    """
    media = media_manager.read_recently_downloaded(limit, offset)
    return media


@media_router.get("/search", tags=["Search"])
async def search_media(query: str) -> list[SearchMedia]:
    """Search media by query. \n
    Args:
        query (str): Search query. \n
    Returns:
        list[SearchMedia]: List of search media objects. \n
    """
    media_list = media_manager.search(query)
    search_media_list: list[SearchMedia] = []
    for media in media_list:
        media_data = media.model_dump()
        search_media = SearchMedia.model_validate(media_data)
        search_media_list.append(search_media)
    return search_media_list


@media_router.get(
    "/{media_id}",
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "model": ErrorResponse,
            "description": "Unexpected error",
        },
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "Media Not Found",
        },
    },
)
async def get_media_by_id(media_id: int) -> MediaRead:
    """Read one media item. \n
    Args:
        media_id (int): ID of the media item. \n
    Returns:
        MediaRead: The media item. \n
    """
    try:
        media = media_manager.read(media_id)
    except Exception as e:
        raise errors.as_http_error(
            e,
            logger=logger,
            action="Read media",
            safe_status=status.HTTP_404_NOT_FOUND,
        )
    return media


@media_router.get(
    "/{media_id}/downloads",
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "model": ErrorResponse,
            "description": "Unexpected error",
        },
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "Media Not Found",
        },
    },
)
async def get_media_downloads(media_id: int) -> list[DownloadRead]:
    """Get all downloads for a specific media item.
    Args:
        media_id (int): The ID of the media item.
    Returns:
        list[DownloadRead]: List of download objects for the media item.
    """
    try:
        # Verify media exists first
        media = media_manager.read(media_id)
        if not media:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Media with id {media_id} not found",
            )

        # Get downloads for this media using dedicated download manager
        downloads = download_manager.read_by_media_id(media_id)
        return downloads

    except HTTPException:
        raise
    except Exception as e:
        raise errors.as_http_error(
            e,
            logger=logger,
            action="Read the downloads of media",
            safe_status=status.HTTP_404_NOT_FOUND,
        )


@media_router.get(
    "/{media_id}/pending",
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "model": ErrorResponse,
            "description": "Unexpected error",
        },
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "Media Not Found",
        },
    },
)
async def get_media_pending(media_id: int) -> MediaPendingView:
    """Get the per-profile download matrix for a media item. \n
    For every profile: whether it matches this media, whether it is
    satisfied (and by which download — own, claimed, or a stop-monitoring
    profile's), or pending/backing-off with attempt info. This is the same
    satisfaction rule the download task uses — the UI and the task can
    never disagree. \n
    Args:
        media_id (int): The ID of the media item. \n
    Returns:
        MediaPendingView: Profile matrix for the media item. \n
    """
    try:
        media = media_manager.read(media_id)
    except Exception as e:
        raise errors.as_http_error(
            e,
            logger=logger,
            action="Read the pending trailers of media",
            safe_status=status.HTTP_404_NOT_FOUND,
        )
    profiles = trailerprofile.get_trailerprofiles()
    return compute_media_pending(media, profiles)


@media_router.put(
    "/{media_id}/downloads/{download_id}/ignore",
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "Media or Download Not Found",
        },
        status.HTTP_409_CONFLICT: {
            "model": ErrorResponse,
            "description": "A profile owns the download",
        },
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "model": ErrorResponse,
            "description": "Unexpected error updating the download",
        },
    },
)
async def ignore_download(
    media_id: int, download_id: int, ignored: bool = True
) -> str:
    """Ignore a download that has no profile, or stop ignoring it. \n
    For a file that the files scan found and that is not a trailer or
    extra for Trailarr, for example a special in an `Extras` folder. The
    file stays on disk. No profile claims an ignored download, and the
    "no profile" warning leaves it out. \n
    Args:
        media_id (int): The ID of the media item the download belongs to.
        download_id (int): The ID of the download to update.
        ignored (bool): True to ignore the download, False to stop. \n
    Returns:
        str: Message indicating the result.
    """
    try:
        download = download_manager.read(download_id)
        if download.media_id != media_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=(
                    f"Download with id {download_id} does not belong to"
                    f" media {media_id}"
                ),
            )
        download_manager.set_ignored(download_id, ignored)
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    except ItemNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(e)
        )
    except Exception as e:
        logger.exception(
            f"Trailarr could not change the download {download_id}: {e}",
            **logger.media(media_id),
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Trailarr could not change the download.",
        )
    if ignored:
        msg = f"Trailarr ignores the file '{download.file_name}'."
    else:
        msg = f"Trailarr stopped ignoring the file '{download.file_name}'."
    logger.info(msg, **logger.media(media_id))
    await websockets.ws_manager.broadcast(msg, "Success", reload="downloads")
    return msg


@media_router.put(
    "/{media_id}/downloads/{download_id}/profile",
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "Media, Download or Profile Not Found",
        },
        status.HTTP_409_CONFLICT: {
            "model": ErrorResponse,
            "description": "The profile does not suit the media item or the season",
        },
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "model": ErrorResponse,
            "description": "Unexpected error updating the download",
        },
    },
)
async def update_download_profile(
    media_id: int, download_id: int, profile_id: int
) -> str:
    """Set the trailer profile that owns a download. \n
    Used to manually attribute downloads recorded without a profile
    (profile_id=0), e.g. trailers found on disk that couldn't be linked
    to a profile automatically. \n
    Args:
        media_id (int): The ID of the media item the download belongs to.
        download_id (int): The ID of the download to update.
        profile_id (int): The ID of the trailer profile to attribute it to. \n
    Returns:
        str: Message indicating the result.
    """
    logger.info(
        f"Assigning download {download_id} to trailer profile"
        f" {profile_id}.",
        **logger.media(media_id),
    )
    try:
        download = download_manager.read(download_id)
        if download.media_id != media_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=(
                    f"Download with id {download_id} does not belong to"
                    f" media {media_id}"
                ),
            )
        profile = trailerprofile.get_trailerprofile(profile_id)
        media = media_manager.read(media_id)
        check_profile_kind(profile, media)
        # A per-season profile owns season videos only, and another profile
        # owns no season video (#787 review).
        check_profile_season(profile, media, download.season_number)
        # The person says what the file is: the download takes the type
        # of the profile (Phase 9). The assignment is user-owned state.
        download_manager.update_profile_id(
            download_id, profile_id, video_type=profile.video_type
        )
        event_manager.track_download_attributed(
            media_id=media_id,
            download_name=download.file_name,
            profile_name=profile.customfilter.filter_name,
            source=EventSource.USER,
            source_detail="MediaDetails",
        )
        msg = (
            f"Download '{download.file_name}' assigned to profile"
            f" '{profile.customfilter.filter_name}'"
        )
        await websockets.ws_manager.broadcast(
            msg, "Success", reload="downloads"
        )
        return msg
    except HTTPException:
        raise
    except (ProfileKindError, ProfileSeasonError) as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    except ItemNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(e)
        )
    except Exception as e:
        logger.exception(
            f"Could not assign download {download_id} to trailer profile"
            f" {profile_id}: {e}",
            **logger.media(media_id),
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update download profile",
        )


@media_router.get(
    "/{media_id}/files",
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "model": ErrorResponse,
            "description": "Unexpected error",
        },
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "Media Not Found",
        },
    },
)
async def get_media_files(media_id: int) -> FileFolderInfoRead:
    """Get media files by ID. \n
    Args:
        media_id (int): ID of the media item. \n
    Returns:
        FileFolderInfoRead: Folder information. \n
    Raises:
        HTTPException (404): If the media or files are not found. \n
    """
    try:
        media = media_manager.read(media_id)
        if not media.folder_path:
            raise Exception("Media has no folder path!")
        files = files_manager.read_by_media_id(media_id)
        if not files:
            raise Exception("No files found in media folder!")
        return files
    except Exception as e:
        raise errors.as_http_error(
            e,
            logger=logger,
            action="Read the files of media",
            safe_status=status.HTTP_404_NOT_FOUND,
        )


@media_router.post(
    "/{media_id}/rescan_files",
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "Media Not Found",
        },
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "model": ErrorResponse,
            "description": "Unexpected error",
        },
    },
)
async def rescan_media_files(media_id: int) -> str:
    """Rescan media files by ID. \n
    Args:
        media_id (int): ID of the media item. \n
    Returns:
        str: Rescanning media files message. \n
    """
    try:
        media = media_manager.read(media_id)
        if not media.folder_path:
            raise Exception("Media has no folder path!")
        await scan_media_folder(media)
        msg = "Trailarr scanned the files of this media item again."
        logger.info(msg)
        await websockets.ws_manager.broadcast(msg, "Success", reload="files")
        return msg
    except Exception as e:
        raise errors.as_http_error(
            e,
            logger=logger,
            action="Rescan the media files",
            safe_status=status.HTTP_404_NOT_FOUND,
        )


@media_router.post(
    "/{media_id}/download",
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "Media, Profile or Folder Not Found",
        },
        status.HTTP_409_CONFLICT: {
            "model": ErrorResponse,
            "description": "The profile does not suit the media item or the season",
        },
    },
)
async def download_media_trailer(
    media_id: int, profile_id: int, yt_id: str = "", season: int | None = None
) -> str:
    """Download trailer for media by ID. \n
    Args:
        media_id (int): ID of the media item.
        profile_id (int): ID of the trailer profile to use for downloading.
        yt_id (str, Optional=""): YouTube ID of the trailer.
        season (int | None, Optional=None): The season, for a per-season
            profile (Phase 10).\n
    Returns:
        str: Downloading trailer message.
    """
    if yt_id:
        logger.info(
            "Trailarr downloads a video for this media item from the"
            f" YouTube video '{yt_id}'.",
            **logger.media(media_id),
        )
    else:
        logger.info(
            "Trailarr downloads a video for this media item.",
            **logger.media(media_id),
        )
    try:
        return download_trailer_by_id(media_id, profile_id, yt_id, season)
    except (ProfileKindError, ProfileSeasonError) as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    except (
        ItemNotFoundError,
        FolderPathEmptyError,
        FolderNotFoundError,
    ) as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@media_router.post(
    "/{media_id}/monitor",
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "model": ErrorResponse,
            "description": "Unexpected error",
        },
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "Media Not Found",
        },
    },
)
async def monitor_media(media_id: int, monitor: bool = True) -> str:
    """Turn monitoring on or off for one media item. \n
    Args:
        media_id (int): ID of the media item.
        monitor (bool, Optional=True): True to monitor it, False to stop. \n
    Returns:
        str: A line that says what changed.
    """
    logger.info(
        f"Trailarr changes the monitor status of this media item.",
        **logger.media(media_id),
    )
    try:
        result = media_service.set_monitoring(media_id, monitor)
        await websockets.ws_manager.broadcast(
            result.message,
            "Success" if result.ok else "Error",
            reload=result.reload,
        )
        return result.message
    except Exception as e:
        await websockets.ws_manager.broadcast(
            "Error changing Monitor status!", "Error", reload="media"
        )
        raise errors.as_http_error(
            e,
            logger=logger,
            action="Change the monitor status",
            safe_status=status.HTTP_404_NOT_FOUND,
        )


@media_router.post(
    "/{media_id}/update",
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "model": ErrorResponse,
            "description": "Unexpected error",
        },
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "Media Not Found",
        },
        status.HTTP_406_NOT_ACCEPTABLE: {
            "model": ErrorResponse,
            "description": "Invalid YouTube URL/ID",
        },
        status.HTTP_409_CONFLICT: {
            "model": ErrorResponse,
            "description": "TMDB lists the video for this item already",
        },
    },
    deprecated=True,
)
async def update_yt_id(media_id: int, yt_id: str) -> str:
    """Add the trailer that you chose for one media item. \n
    🚨Deprecated, use `POST /media/{media_id}/videos` instead.🚨 \n
    Phase 9 removed the `youtube_trailer_id` field (H9). This endpoint
    now adds the id as a known video of type `trailer`, which is what
    `POST /media/{media_id}/videos` does. An empty id is rejected: use
    `DELETE /media/{media_id}/videos/{video_id}` to remove a video. \n
    Args:
        media_id (int): ID of the media item.
        yt_id (str): The YouTube ID, or a YouTube URL to read it from. \n
    Returns:
        str: A line that says what changed.
    """
    logger.info(
        "Trailarr adds the trailer that you chose for this media item.",
        **logger.media(media_id),
    )
    video_id = _read_youtube_id(yt_id)
    try:
        media_service.add_video(media_id, video_id, video_type="trailer")
    except VideoListedByTmdbError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    except Exception as e:
        raise errors.as_http_error(
            e,
            logger=logger,
            action="Update the YouTube ID",
            safe_status=status.HTTP_404_NOT_FOUND,
        )
    msg = "Trailarr added the trailer that you chose."
    await websockets.ws_manager.broadcast(msg, "Success", reload="media")
    return msg


@media_router.get(
    "/{media_id}/videos",
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "model": ErrorResponse,
            "description": "Unexpected error",
        },
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "Media Not Found",
        },
    },
)
async def get_media_videos(media_id: int) -> list[MediaVideoRead]:
    """Every video Trailarr knows for one media item. \n
    The list is in the order a download would use: the video you chose,
    then the trailers TMDB lists, then the id from Radarr or Sonarr, then
    a result of an earlier search. \n
    Args:
        media_id (int): ID of the media item. \n
    Returns:
        list[MediaVideoRead]: The known videos, best first.
    """
    try:
        return media_service.list_videos(media_id)
    except Exception as e:
        raise errors.as_http_error(
            e,
            logger=logger,
            action="Read the known videos",
            safe_status=status.HTTP_404_NOT_FOUND,
        )


@media_router.post(
    "/{media_id}/videos",
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "model": ErrorResponse,
            "description": "Unexpected error",
        },
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "Media Not Found",
        },
        status.HTTP_406_NOT_ACCEPTABLE: {
            "model": ErrorResponse,
            "description": "Invalid YouTube URL/ID",
        },
        status.HTTP_409_CONFLICT: {
            "model": ErrorResponse,
            "description": "TMDB lists the video for this item already",
        },
    },
)
async def add_media_video(
    media_id: int, yt_id: str, language: str = "", video_type: str = "trailer"
) -> MediaVideoRead:
    """Add a video that you chose for one media item. \n
    Trailarr tries your video before every other source, and no task ever
    removes it. \n
    Args:
        media_id (int): ID of the media item.
        yt_id (str): The YouTube ID, or a YouTube URL to read it from.
        language (str, Optional=""): The language the video is in, as a
            2-letter code. A profile that asks for that language can then
            use it. Empty suits a profile that takes any language.
        video_type (str, Optional="trailer"): What the video is: `trailer`,
            `teaser`, `clip`, `featurette`, `behind_the_scenes`, `bloopers`
            or `other`. A profile of that type can then use it. \n
    Returns:
        MediaVideoRead: The video that was added. 

    Raises:
        409: TMDB lists the video for this item already. Download it from
            the known videos instead.
    """
    video_id = _read_youtube_id(yt_id)
    try:
        row = media_service.add_video(
            media_id, video_id, language or None, video_type=video_type
        )
    except VideoListedByTmdbError as e:
        # The user asked for a video that TMDB lists. Trailarr keeps the
        # TMDB row, so the TMDB badge of its download stays (#748).
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    except Exception as e:
        raise errors.as_http_error(
            e,
            logger=logger,
            action="Add the video",
            safe_status=status.HTTP_404_NOT_FOUND,
        )
    await websockets.ws_manager.broadcast(
        "Trailarr added your video.", "Success", reload="media"
    )
    return row


async def _delete_media_video(
    media_id: int, video_id: str, season: int | None = None
) -> str:
    try:
        removed = media_service.remove_video(media_id, video_id, season)
    except Exception as e:
        raise errors.as_http_error(
            e,
            logger=logger,
            action="Remove the video",
            safe_status=status.HTTP_404_NOT_FOUND,
        )
    if not removed:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="This media item does not have that video.",
        )
    await websockets.ws_manager.broadcast(
        "Trailarr removed the video.", "Success", reload="media"
    )
    return "Trailarr removed the video."


@media_router.delete(
    "/{media_id}/videos",
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "model": ErrorResponse,
            "description": "Unexpected error",
        },
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "Video Not Found",
        },
    },
)
async def delete_media_video_by_query(
    media_id: int, video_id: str, season: int | None = None
) -> str:
    """Remove one known video from a media item. \n
    Takes `video_id` as a query parameter so any stored value — even one with
    slashes or query characters from an older version — can be removed safely. \n
    Args:
        media_id (int): ID of the media item.
        video_id (str): The video ID to remove.
        season (int | None): The season of the video. Leave it out for
            the video of the movie or of the whole show. \n
    Returns:
        str: A line that says what changed.
    """
    return await _delete_media_video(media_id, video_id, season)


@media_router.delete(
    "/{media_id}/videos/{video_id}",
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "model": ErrorResponse,
            "description": "Unexpected error",
        },
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "Video Not Found",
        },
    },
)
async def delete_media_video(
    media_id: int, video_id: str, season: int | None = None
) -> str:
    """Remove one known video from a media item. \n
    Args:
        media_id (int): ID of the media item.
        video_id (str): The YouTube ID to remove.
        season (int | None): The season of the video. Leave it out for
            the video of the movie or of the whole show. \n
    Returns:
        str: A line that says what changed.
    """
    return await _delete_media_video(media_id, video_id, season)


# The add box takes one video. A pasted command or a list of links was
# stored whole before, and its delete button then failed (Discord report).
_INVALID_YOUTUBE_ID = (
    "Trailarr could not read a YouTube video from this text. Paste a YouTube"
    " link or an 11-character video id."
)

_YOUTUBE_URL_PREFIXES = (
    "http://",
    "https://",
    "youtube.com/",
    "www.youtube.com/",
    "m.youtube.com/",
    "music.youtube.com/",
    "youtu.be/",
)


def _read_youtube_id(yt_id: str) -> str:
    """Take the YouTube id out of what the user typed.

    Raises:
        HTTPException: 406 when the value is not a YouTube id or URL.
    """
    yt_id = (yt_id or "").strip()
    if not yt_id or any(ch.isspace() for ch in yt_id):
        raise HTTPException(
            status_code=status.HTTP_406_NOT_ACCEPTABLE,
            detail=_INVALID_YOUTUBE_ID,
        )
    if yt_id.lower().startswith(_YOUTUBE_URL_PREFIXES):
        extracted = trailer_utils.extract_youtube_id(yt_id)
        if not extracted:
            raise HTTPException(
                status_code=status.HTTP_406_NOT_ACCEPTABLE,
                detail=_INVALID_YOUTUBE_ID,
            )
        yt_id = extracted
    if not trailer_utils.is_valid_youtube_id(yt_id):
        raise HTTPException(
            status_code=status.HTTP_406_NOT_ACCEPTABLE,
            detail=_INVALID_YOUTUBE_ID,
        )
    return yt_id


@media_router.post(
    "/{media_id}/search",
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "Media or Profile Not Found",
        },
        status.HTTP_409_CONFLICT: {
            "model": ErrorResponse,
            "description": "The profile does not suit the media item or the season",
        },
    },
)
async def search_for_trailer(
    media_id: int, profile_id: int, season: int | None = None
) -> str:
    """Search for trailer for media by ID. \n
    Args:
        media_id (int): ID of the media item.
        profile_id (int): ID of the trailer profile to use.
        season (int | None, Optional=None): The season, for a per-season
            profile (Phase 10).\n
    Returns:
        str: Youtube ID of the trailer if found, else empty string. \n
    """
    try:
        media = media_manager.read(media_id)
        profile = trailerprofile.get_trailerprofile(profile_id)
    except ItemNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    kind = video_type_label(profile.video_type).lower()
    try:
        check_profile_kind(profile, media)
        check_profile_season(profile, media, season)
    except (ProfileKindError, ProfileSeasonError) as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    if profile.search_youtube and not can_search(profile, season):
        # The query of the show finds the show trailer (Phase 10).
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"The search query of the profile"
                f" '{profile.customfilter.filter_name}' has no"
                " {season_number}, so it finds the video of the show, not"
                " of one season. Add {season_number} to the query to"
                " search for a season."
            ),
        )
    if not profile.search_youtube:
        # Search YouTube is off for the profile: it takes known videos
        # only (Phase 9, decision 5 as amended).
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Search YouTube is off for the profile"
                f" '{profile.customfilter.filter_name}'. It takes its"
                f" {kind} from the known videos only. Turn Search YouTube"
                " on in the profile to search."
            ),
        )
    logger.info(
        f"Trailarr searches YouTube for the {kind} of this media item.",
        **logger.media(media_id),
    )

    if yt_id := trailer_search.search_yt_for_trailer(
        media, profile, season=season
    ):
        # The result is remembered as a SEARCH video, so the next run does
        # not search again and the Known videos list shows it (Phase 9
        # dropped the `media.youtube_trailer_id` column, H9).
        # The result takes the type of the profile that searched, and the
        # old id is the first video of that type (a featurette search
        # changes which featurette comes first, not which trailer).
        old_yt_id = media_service.first_video_id(
            media_id, profile.video_type, season=season
        )
        trailer_search._remember_search_result(
            media, yt_id, video_type=profile.video_type, season=season
        )
        event_manager.track_youtube_id_changed(
            media_id=media_id,
            old_yt_id=old_yt_id,
            new_yt_id=yt_id,
            source=EventSource.USER,
            source_detail="UserSearch",
        )
        msg = f"Trailarr found the {kind} for '{media.title}': {yt_id}."
        logger.info(msg, **logger.media(media_id))
        await websockets.ws_manager.broadcast(msg, "Success", reload="media")
        return yt_id
    msg = f"Trailarr found no {kind} for '{media.title}'."
    logger.info(msg, **logger.media(media_id))
    await websockets.ws_manager.broadcast(msg, "Error", reload="media")
    return ""


async def _delete_trailer_and_report(media_id: int) -> str:
    """Delete the trailers of one media item and tell the user.

    The batch action shares this, so a batch delete still sends one message
    per item. It is a plain function rather than the endpoint itself: a
    route handler calling another route handler hides where the work is.
    """
    logger.info(
        f"Trailarr deletes the trailers of this media item.",
        **logger.media(media_id),
    )
    try:
        result = await media_service.delete_trailers(media_id)
        await websockets.ws_manager.broadcast(
            result.message,
            "Success" if result.ok else "Error",
            reload=result.reload,
        )
        return result.message
    except Exception as e:
        await websockets.ws_manager.broadcast(
            "Error deleting trailer!", "Error", reload="media"
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(e)
        )


@media_router.delete(
    "/{media_id}/trailer",
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "Media Not Found",
        }
    },
    deprecated=True,
)
async def delete_media_trailer(media_id: int) -> str:
    """Delete all trailers for media by ID. \n
    ## Warning:
        🚨Deprecated, use `/files/delete` instead.🚨
    Args:
        media_id (int): ID of the media item. \n
    Returns:
        str: Deleting trailer message.
    """
    return await _delete_trailer_and_report(media_id)


def _tag_media(action: str, tag_id: int, media_ids: list[int]) -> str:
    """Put a tag on media items, or take it off, in one statement (#491).

    Raises:
        ItemNotFoundError: If no tag has this id.
    """
    tag = tag_manager.read(tag_id)
    if action == "tag":
        count = tag_manager.add_to_media(tag_id, media_ids)
        return f"Trailarr put the tag '{tag.name}' on {_items(count)}."
    count = tag_manager.remove_from_media(tag_id, media_ids)
    return f"Trailarr took the tag '{tag.name}' off {_items(count)}."


def _items(count: int) -> str:
    return f"{count} media item" if count == 1 else f"{count} media items"


@media_router.post(
    "/batch_update",
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "model": ErrorResponse,
            "description": "Unexpected error",
        },
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "Media Not Found",
        },
        status.HTTP_409_CONFLICT: {
            "model": ErrorResponse,
            "description": "The profile does not suit the media item or the season",
        },
    },
)
async def batch_update_media(update: BatchUpdate) -> None:
    """Batch update media by their IDs. \n
    Available update types are: \n
    - monitor: Monitor media items. \n
    - unmonitor: Unmonitor media items. \n
    - delete: Delete media items. \n
    - download: Download trailers for media items. \n
    - tag: Put the tag `tag_id` on media items. \n
    - untag: Take the tag `tag_id` off media items. \n
    Args:
        update (BulkUpdate): Bulk update object with media ids and update type.
    Returns:
        str: Monitoring message.
    """
    logger.info(f"Trailarr updates {len(update.media_ids)} media items.")
    try:
        msg = ""
        if update.action == "monitor":
            msg = media_service.set_monitoring_bulk(update.media_ids, True)
        elif update.action == "unmonitor":
            msg = media_service.set_monitoring_bulk(update.media_ids, False)
        elif update.action == "delete":
            for media_id in update.media_ids:
                try:
                    await _delete_trailer_and_report(media_id)
                except HTTPException:
                    # The helper already told the user about this item.
                    # Go on with the next item.
                    continue
        elif update.action == "download":
            if not update.profile_id or update.profile_id <= 0:
                msg = "No trailer profile ID provided!"
                await websockets.ws_manager.broadcast(msg, "Error")
                return
            batch_download_trailers(update.profile_id, update.media_ids)
        elif update.action in ("tag", "untag"):
            if not update.tag_id or update.tag_id <= 0:
                msg = "No tag ID provided!"
                await websockets.ws_manager.broadcast(msg, "Error")
                return
            msg = _tag_media(update.action, update.tag_id, update.media_ids)
        if msg:
            logger.info(msg)
            await websockets.ws_manager.broadcast(
                msg, "Success", reload="media"
            )
            return
    except (ProfileKindError, ProfileSeasonError) as e:
        # The profile does not suit the selection: a conflict, not a
        # missing item (#787 review).
        await websockets.ws_manager.broadcast(str(e), "Error", reload="media")
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    except Exception as e:
        await websockets.ws_manager.broadcast(
            f"Error updating Media! {e}", "Error", reload="media"
        )
        logger.error(e)
        raise errors.as_http_error(
            e,
            logger=logger,
            action="Update media",
            safe_status=status.HTTP_404_NOT_FOUND,
        )
