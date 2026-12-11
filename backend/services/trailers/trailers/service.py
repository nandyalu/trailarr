"""Record what happened to a trailer file in the downloads table.

A download row is the record that a trailer exists: its path, its size, its
resolution and its hash. The scan and the download flow both write here.
"""

import os
from datetime import datetime, timezone

from quiv import JobCancelledError

from app_logger import ModuleLogger
import database.manager.download as download_manager
from database.models.download import (
    UNKNOWN_YOUTUBE_ID,
    DownloadCreate,
    DownloadRead,
)
from database.models.media import MediaRead
from database.models.video_type import (
    DEFAULT_VIDEO_TYPE,
    is_trailer_type,
    season_from_path,
)
from services.trailers.video_analysis import VideoInfo, get_media_info
from services.files.files_handler import FilesHandler

logger = ModuleLogger("DownloadService")

DEFAULT_RESOLUTION = 1080
VALID_RESOLUTIONS = [240, 360, 480, 720, 1080, 1440, 2160]
RESOLUTION_DICT = {
    "SD": 360,
    "FSD": 480,
    "HD": 720,
    "FHD": 1080,
    "QHD": 1440,
    "UHD": 2160,
}


def get_resolution_label(height: int) -> int:
    """Convert resolution dimensions to standard labels (e.g., 1080p, 2160p).
    Gets the closest standard resolution label based on height.
    Args:
        height (int | str): The height dimension or resolution label.
    Returns:
        int: Standard resolution label (e.g., 1080, 2160).
    """
    resolution = DEFAULT_RESOLUTION
    if isinstance(height, int):
        resolution = height

    if isinstance(height, str):
        # Check if value is like HD/UHD etc.
        if height.upper() in RESOLUTION_DICT:
            return RESOLUTION_DICT[height.upper()]
        # Else, Convert to lowercase and remove 'p' from the end if present
        resolution = height.lower()
        resolution = resolution.rstrip("p")
        if not resolution.isdigit():
            return DEFAULT_RESOLUTION
        resolution = int(resolution)

    # If resolution is valid, return it
    if resolution in VALID_RESOLUTIONS:
        return resolution
    # Find the closest resolution. Ex: 1079 -> 1080
    closest_resolution = min(
        VALID_RESOLUTIONS, key=lambda res: abs(res - resolution)
    )
    return closest_resolution


def compute_file_hash(file_path: str) -> str:
    """Compute the hash of a file using FilesHandler.
    Args:
        file_path (str): The path to the file.
    Returns:
        str: The computed file hash.
    """
    try:
        return FilesHandler.compute_file_hash(file_path)
    except Exception as e:
        logger.error(
            f"Trailarr could not compute the hash of '{file_path}': {e}"
        )
        return ""


def find_youtube_id(media_info: VideoInfo) -> str:
    """Find the YouTube ID of a trailer file from its metadata.

    A file that yt-dlp wrote carries the id in its tags. A file found by a
    scan has no id, and nothing else can say which video it is: Phase 9
    dropped `media.youtube_trailer_id` (H9), the single id that the old
    code took when the file was less than an hour old.

    Args:
        media_info (VideoInfo): The video info object.
    Returns:
        str: The YouTube ID if found, else `unknown0000`.
    """
    return media_info.youtube_id or UNKNOWN_YOUTUBE_ID


def _extract_metadata_fields(
    media_info: VideoInfo,
    file_path: str,
    size: int,
    *,
    with_hash: bool = True,
) -> dict:
    """Extract the physical-file-derived metadata fields shared by new-download
    recording and re-analysis after an in-place content change.
    Args:
        media_info (VideoInfo): The ffprobe-derived video info for the file.
        file_path (str): Path to the file (used to compute the content hash).
        size (int): The size of the file at `file_path`, from `os.stat`.
            The video info of a new download comes from the file in the
            temporary folder, so its size is not the size of the trailer
            (#705).
        with_hash (bool): Whether to read the whole file for its hash.
            False stores an empty hash.
    Returns:
        dict: Fields suitable for merging into a DownloadCreate payload —
            file_hash, size, resolution, file_format, video_format,
            audio_format, audio_language, subtitle_format, subtitle_language,
            duration.
    """
    video_stream = next(
        (s for s in media_info.streams if s.codec_type == "video"), None
    )
    audio_stream = next(
        (s for s in media_info.streams if s.codec_type == "audio"), None
    )
    subtitle_stream = next(
        (s for s in media_info.streams if s.codec_type == "subtitle"), None
    )

    resolution = DEFAULT_RESOLUTION
    if video_stream:
        resolution = get_resolution_label(video_stream.coded_height)

    return {
        "file_hash": compute_file_hash(file_path) if with_hash else "",
        "size": size,
        "resolution": resolution,
        "file_format": media_info.format_name,
        "video_format": video_stream.codec_name if video_stream else "N/A",
        "audio_format": audio_stream.codec_name if audio_stream else "N/A",
        "audio_language": (
            audio_stream.language
            if audio_stream and audio_stream.language
            else None
        ),
        "subtitle_format": (
            subtitle_stream.codec_name if subtitle_stream else None
        ),
        "subtitle_language": (
            subtitle_stream.language
            if subtitle_stream and subtitle_stream.language
            else None
        ),
        "duration": media_info.duration_seconds,
    }


async def record_new_trailer_download(
    media: MediaRead,
    profile_id: int,
    file_path: str,
    youtube_video_id: str | None = None,
    video_info: VideoInfo | None = None,
    video_type: str = DEFAULT_VIDEO_TYPE,
    unless_tracked: bool = False,
    season_number: int | None = None,
) -> bool:
    """
    Records a new trailer download in the database with comprehensive metadata.
    Args:
        media (MediaRead): The media object.
        profile_id (int): The ID of the TrailerProfile used for download.
        file_path (str): The path to the downloaded file.
        youtube_video_id (str | None): The YouTube video ID of the trailer.
        video_info (VideoInfo | None): Pre-analyzed video info to avoid
            redundant ffprobe calls. If None, will analyze the file.
        video_type (str): The kind of video: the type of the profile for a
            download, or what the name of the file says for a scanned file.
        unless_tracked (bool): Record nothing when an active download has
            the path. The disk scan sets it: a restore can give the file
            to a deleted download while the scan examines it.
        season_number (int | None): The season of the video, when the
            caller knows it (a download for a season unit). Without it, a
            file in a season folder of a series takes the season of the
            folder.
    Returns:
        bool: True when the download is in the database. A caller that
            deletes an old trailer must check this first. With
            `unless_tracked`, False also when an active download has the
            path.
    """
    logger.debug(
        f"Trailarr records a new trailer download for '{media.title}'.",
        **logger.media(media.id),
    )
    try:
        # Use provided video info or analyze the file
        media_info = video_info
        if not media_info:
            media_info = get_media_info(file_path)
        if not media_info:
            logger.error(
                f"Trailarr could not read the video information of"
                f" '{file_path}'."
            )
            return False

        # Get file timestamps from the actual final path (may differ from original)
        file_stat = os.stat(file_path)
        file_created_at = datetime.fromtimestamp(
            file_stat.st_mtime, tz=timezone.utc
        )
        file_updated_at = datetime.fromtimestamp(
            file_stat.st_ctime, tz=timezone.utc
        )

        # The hash exists so that the scan recognizes a trailer that
        # Trailarr made after a rename. An extra of another type is a
        # file that a person placed: it is never renamed by Trailarr, and
        # reading a 20 GB featurette in full for a hash it never uses
        # made the first scan after the upgrade take hours. The ffprobe
        # above stays: the row needs the duration and the streams.
        metadata = _extract_metadata_fields(
            media_info,
            file_path,
            file_stat.st_size,
            with_hash=is_trailer_type(video_type),
        )

        # Get youtube video id
        yt_id = find_youtube_id(media_info)
        if yt_id == UNKNOWN_YOUTUBE_ID and youtube_video_id:
            yt_id = youtube_video_id

        # Create download record with comprehensive metadata
        download = DownloadCreate(
            path=file_path,
            file_name=os.path.basename(file_path),
            **metadata,
            youtube_id=yt_id,
            youtube_channel=media_info.youtube_channel,
            file_exists=True,
            profile_id=profile_id,
            video_type=video_type,
            # Phase 10: a file in a season folder is a season video.
            season_number=(
                season_number
                if season_number is not None
                else None
                if media.is_movie
                else season_from_path(file_path, media.folder_path)
            ),
            media_id=media.id,
            added_at=file_created_at,
            updated_at=file_updated_at,
        )

        # Save to database using dedicated download manager
        if unless_tracked:
            if download_manager.create_if_path_untracked(download) is None:
                logger.debug(
                    f"An active download of '{media.title}' has the file"
                    f" '{file_path}'. Trailarr does not record it again.",
                    **logger.media(media.id),
                )
                return False
        else:
            download_manager.create(download)
        logger.debug(
            f"Trailarr recorded the new trailer download for '{media.title}'.",
            **logger.media(media.id),
        )
        return True

    except JobCancelledError:
        # ffprobe was stopped because the job was cancelled. Let it propagate.
        raise
    except Exception as e:
        logger.error(
            f"Trailarr could not record the new trailer download for"
            f" '{media.title}': {e}",
            **logger.media(media.id),
        )
        return False


async def rename_trailer_download(
    download: DownloadRead, new_path: str
) -> bool:
    """Update path/file_name for a download whose file was renamed or moved on
    disk. Used when a disk file is matched to an existing download by content
    hash at a different path — keeps history/metadata on the same row instead
    of deleting the old record and creating a new one.
    Args:
        download (DownloadRead): The existing download record.
        new_path (str): The file's new path on disk.
    Returns:
        bool: True if the update succeeded, False otherwise.
    """
    try:
        updated = download.model_dump()
        updated["path"] = new_path
        updated["file_name"] = os.path.basename(new_path)
        download_manager.update(download.id, DownloadCreate(**updated))
        return True
    except Exception as e:
        logger.error(
            f"Trailarr could not move the download {download.id} to"
            f" '{new_path}': {e}"
        )
        return False


async def reanalyze_trailer_download(
    download: DownloadRead,
    file_path: str,
    video_info: VideoInfo | None = None,
    with_hash: bool = True,
) -> bool:
    """Recompute physical-file metadata for a download whose file content
    changed on disk (e.g. the user re-encoded or trimmed it outside the app,
    or changed its tracks). Refreshes hash, size, codecs, and duration,
    while deliberately preserving provenance fields (youtube_id,
    youtube_channel, profile_id, added_at, media_id) since an external edit
    doesn't change how/when we originally got this trailer.

    The row takes `file_path` and is marked as on disk: the file can have a
    new name, and a deleted download can come back (#733).
    Args:
        download (DownloadRead): The existing download record.
        file_path (str): The file's path on disk.
        video_info (VideoInfo | None): The ffprobe result of the file, when
            the caller has it already. None runs ffprobe.
        with_hash (bool): Whether to read the whole file for its hash.
            Trailarr hashes the trailers only, as in
            `record_new_trailer_download`.
    Returns:
        bool: True if the re-analysis succeeded, False otherwise.
    """
    try:
        media_info = video_info or get_media_info(file_path)
        if not media_info:
            logger.error(f"Failed to get media info for {file_path}")
            return False

        file_stat = os.stat(file_path)
        metadata = _extract_metadata_fields(
            media_info, file_path, file_stat.st_size, with_hash=with_hash
        )

        updated = download.model_dump()
        updated.update(metadata)
        updated["path"] = file_path
        updated["file_name"] = os.path.basename(file_path)
        updated["file_exists"] = True
        updated["updated_at"] = datetime.fromtimestamp(
            file_stat.st_ctime, tz=timezone.utc
        )
        download_manager.update(download.id, DownloadCreate(**updated))
        return True
    except JobCancelledError:
        # ffprobe was stopped because the job was cancelled. Let it propagate.
        raise
    except Exception as e:
        logger.error(
            f"Trailarr could not examine the download {download.id} at"
            f" '{file_path}': {e}"
        )
        return False
