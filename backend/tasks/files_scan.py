"""Scan the media folders on disk and record what changed.

The scan finds new trailer files, files that were renamed, files that are
gone, and files whose content changed. It writes each change to the
downloads table and tracks an event.

A folder whose storage is unreachable is skipped, never treated as empty:
marking existing trailers as missing because a network drive is down would
make Trailarr download them all again.
"""

import asyncio
import os
import threading
from datetime import datetime, timezone

from quiv import JobCancelledError

from app_logger import ModuleLogger
from config.settings import app_settings
import database.manager.event as event_manager
import database.manager.filefolderinfo as files_manager
import database.manager.download as download_manager
import database.manager.media as media_manager
from database.manager import trailerprofile
from database.models.event import EventSource
from database.models.media import MediaRead
from database.models.video_type import (
    DEFAULT_VIDEO_TYPE,
    classify_extra_name,
    is_trailer_type,
    season_from_path,
    video_type_label,
)
from services.profiles import pick_profile_for_download
from services.trailers.trailers.service import (
    compute_file_hash,
    reanalyze_trailer_download,
    record_new_trailer_download,
    rename_trailer_download,
)
from services.files.media_scanner import MediaScanner
from services.files.restore import (
    find_matching_download,
    probe,
    restore_candidates,
    take_back,
)
from services.files.files_handler import is_disk_available

logger = ModuleLogger("TrailersFilesScan")


def _ctime_matches_stored(ctime: float, stored: datetime) -> bool:
    """Compare filesystem st_ctime (UTC epoch float) to a stored datetime.
    SQLite returns naive datetimes in local time — use .astimezone() to convert
    to UTC, not .replace() which would mislabel local time as UTC."""
    if stored.tzinfo is None:
        stored = stored.astimezone(timezone.utc)
    return abs(ctime - stored.timestamp()) <= 1


def _has_folder_changed(folder_path: str, media_id: int, tz) -> bool:
    """Check the folders of a media item against the stored modified times.

    A new or removed file changes only the folder that holds it. A season
    trailer is two folders down, in `Show/Season 01/Trailers`, so every
    stored folder is checked, not only the first level (Phase 10). A new
    folder changes the folder that holds it, so a new folder at any depth
    is found too.

    Returns True if a scan is needed, False if nothing has changed."""
    stored = files_manager.get_folder_modified_times(media_id)
    if not stored:
        return True  # No stored data — first scan

    try:
        stored_root = stored.get(folder_path)
        if stored_root is None or not _ctime_matches_stored(
            os.stat(folder_path).st_ctime, stored_root
        ):
            return True

        for path, stored_time in stored.items():
            if path == folder_path:
                continue
            # A missing folder raises OSError, and the scan runs.
            if not _ctime_matches_stored(os.stat(path).st_ctime, stored_time):
                return True

        with os.scandir(folder_path) as entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    stored_sub = stored.get(entry.path)
                    ctime = entry.stat(follow_symlinks=False).st_ctime
                    ctime_local = datetime.fromtimestamp(ctime, tz=tz)
                    ctime_utc = ctime_local.astimezone(timezone.utc)
                    if stored_sub is None or not _ctime_matches_stored(
                        ctime_utc.timestamp(), stored_sub
                    ):
                        return True
    except OSError:
        return True  # Can't stat — safer to scan

    return False


def _classified_type(file_path: str) -> str:
    """The stored type that the name and folder of a new file give. A
    file that matches no name is a trailer, as before Phase 9."""
    video_type = classify_extra_name(file_path)
    return video_type.value if video_type else DEFAULT_VIDEO_TYPE


def _handle_folder_gone(media: MediaRead) -> None:
    """Reset stale flags when the media folder is inaccessible or deleted."""
    if media.media_exists:
        media_manager.update_media_exists(media.id, False)


# Moved to services.files.files_handler so the download task can share it; the alias
# keeps this module's historical import path and test patch targets working.
_is_disk_available = is_disk_available


async def _process_trailer_changes(
    media: MediaRead,
    trailer_paths: set[str],
    existing_downloads: list,
    source: EventSource,
) -> tuple[int, int, int, int]:
    """Detect new/renamed/modified trailers and mark deleted downloads.

    Matching is exact-path first; a disk path with no exact match is checked
    against still-unmatched "missing" downloads by content hash to recognize
    a rename/move (same file, keeps its history) before falling back to
    treating it as a genuinely new trailer. A path that matches exactly is
    additionally checked (cheap ctime pre-check, then hash) for in-place
    content edits made outside the app.

    A disk path that matches no hash is then matched by the rules of
    `services/files/restore.py` (#733): the file name, then the YouTube id in
    the metadata of the file. The candidates are the missing downloads, then
    the deleted downloads of the media item. So a file that was renamed and
    edited, for example with new tracks, keeps its download, and a deleted
    download whose file is back takes it again. Either one is analyzed again.

    Returns:
        tuple[int, int, int, int]: (new_trailer_count, missing_trailer_count,
            renamed_trailer_count, modified_trailer_count)
    """
    existing_paths = {d.path for d in existing_downloads}
    downloads_by_path = {d.path: d for d in existing_downloads}
    new_paths = [p for p in trailer_paths if p not in existing_paths]
    missing_downloads = [
        d for d in existing_downloads if d.path not in trailer_paths
    ]

    # --- Pass 1: rename/move detection — match new disk paths to unmatched
    # missing downloads by content hash, so the same row is updated in place
    # instead of deleting the old record and creating a brand-new one.
    renamed_count = 0
    restored_count = 0
    claimed_ids: set[int] = set()
    restored_ids: set[int] = set()
    # (profile id, season) of each download that the scan restored.
    restored_units: set[tuple[int, int | None]] = set()
    deleted_downloads = restore_candidates(media)
    infos_by_path = {}
    still_new_paths = []
    # The classifier runs only for a file with no row: a file that
    # Trailarr made keeps the type its profile gave it (decision 6).
    types_by_path = {
        t_path: _classified_type(t_path) for t_path in new_paths
    }
    for t_path in new_paths:
        match = None
        # Phase 10: a file matches only a download of its own season. A
        # file that moves to another season folder is the video of
        # another unit, so it gets a new row with that season, and the
        # old row is missing (#787 review). A movie has no season.
        t_season = (
            None
            if media.is_movie
            else season_from_path(t_path, media.folder_path)
        )
        # Only hash when there is something to compare against, and only a
        # trailer: the hash exists to recognize a renamed trailer that
        # Trailarr made. An extra that a person placed has no hash (see
        # the loop below), so a rename of one is a new file and a gone
        # file, and a full read of a 20 GB featurette is never needed.
        if missing_downloads and is_trailer_type(types_by_path[t_path]):
            t_hash = await asyncio.to_thread(compute_file_hash, t_path)
            match = next(
                (
                    d
                    for d in missing_downloads
                    if d.id not in claimed_ids
                    and d.season_number == t_season
                    and d.file_hash
                    and d.file_hash == t_hash
                ),
                None,
            )
        if match:
            if await rename_trailer_download(match, t_path):
                renamed_count += 1
                claimed_ids.add(match.id)
                logger.info(
                    f"The trailer file for '{media.title}' has a new name."
                    f" Trailarr recorded the change. Old path:"
                    f" '{match.path}'. New path: '{t_path}'.",
                    **logger.media(media.id),
                )
                event_manager.track_trailer_renamed(
                    media_id=media.id,
                    old_path=match.path,
                    new_path=t_path,
                    source=source,
                    source_detail="FilesScan",
                )
                continue
        if match:
            # The hash matched, but the rename was not written.
            still_new_paths.append(t_path)
            continue
        # No hash match: the file name or the YouTube id. The ffprobe is
        # the one that `record_new_trailer_download` needs anyway.
        candidates = [
            d
            for d in missing_downloads
            if d.id not in claimed_ids and d.season_number == t_season
        ] + [
            d
            for d in deleted_downloads
            if d.id not in restored_ids and d.season_number == t_season
        ]
        if candidates:
            video_info = await probe(t_path)
            infos_by_path[t_path] = video_info
            match = find_matching_download(
                t_path, video_info.youtube_id if video_info else None,
                candidates,
            )
        if match and match.file_exists:
            # A trailer that was renamed and edited: the same row takes the
            # new path and the new analysis.
            if await reanalyze_trailer_download(
                match,
                t_path,
                video_info=infos_by_path.get(t_path),
                with_hash=is_trailer_type(match.video_type),
            ):
                renamed_count += 1
                claimed_ids.add(match.id)
                kind = video_type_label(match.video_type).lower()
                logger.info(
                    f"The {kind} file for '{media.title}' has a new name"
                    " and changed content. Trailarr recorded the change."
                    f" Old path: '{match.path}'. New path: '{t_path}'.",
                    **logger.media(media.id),
                )
                # As for a new file: no event for an extra. An event is
                # permanent, and it goes to the channels that subscribe.
                if is_trailer_type(match.video_type):
                    event_manager.track_trailer_renamed(
                        media_id=media.id,
                        old_path=match.path,
                        new_path=t_path,
                        source=source,
                        source_detail="FilesScan",
                    )
                continue
        elif match and infos_by_path.get(t_path) is not None:
            # A deleted download whose file is back, maybe with a new name
            # or new content. A file of another size is analyzed again.
            # ffprobe must have read the file: without its analysis,
            # Trailarr cannot compare the file with the download.
            video_info = infos_by_path[t_path]
            same_file = (
                match.path == t_path and video_info.size == match.size
            )
            if await take_back(
                match,
                t_path,
                None if same_file else video_info,
                "FilesScan",
                media.title,
            ):
                restored_count += 1
                restored_ids.add(match.id)
                if match.profile_id:
                    restored_units.add((match.profile_id, match.season_number))
                continue
        still_new_paths.append(t_path)

    # New trailer files found on disk that are not yet recorded as downloads.
    # Attribute each to the highest-priority matching profile that doesn't
    # already own an active download for this media (0 if none available).
    new_count = 0
    if still_new_paths:
        _profiles = trailerprofile.get_trailerprofiles()
        # Downloads whose file is gone get marked deleted below (same
        # condition as that loop) — their profiles are free to be claimed
        # by the new files, keeping ownership when a trailer is replaced.
        _stale_ids = {
            d.id
            for d in missing_downloads
            if d.id not in claimed_ids and not os.path.exists(d.path)
        }
        _used_units = {
            (d.profile_id, d.season_number)
            for d in existing_downloads
            if d.profile_id and d.id not in _stale_ids
        } | restored_units
    for t_path in still_new_paths:
        new_count += 1
        _type_value = types_by_path[t_path]
        _season = (
            None
            if media.is_movie
            else season_from_path(t_path, media.folder_path)
        )
        _profile_id = pick_profile_for_download(
            media,
            _profiles,
            _used_units,
            video_type=_type_value,
            season_number=_season,
        )
        if _profile_id:
            _used_units.add((_profile_id, _season))
        logger.info(
            f"Trailarr found a new {_type_value.replace('_', ' ')} file"
            f" for '{media.title}'. Path: '{t_path}'.",
            **logger.media(media.id),
        )
        # A file of another type than trailer is an extra that a person
        # placed, most often found by the first scan after the upgrade to
        # v0.14.0. Two exceptions for these, so that a library of Blu-ray
        # rips does not cost hours and thousands of events:
        # 1. `record_new_trailer_download` skips its hash (see there).
        # 2. No `TRAILER_DETECTED` event: the log line above is the
        #    record. An event is permanent, and it goes to the channels
        #    that subscribe to it.
        # The ffprobe stays: the row needs the duration and the streams.
        # `unless_tracked`: a restore can take the file while the scan
        # examines it. The check runs again under the write lock.
        recorded = await record_new_trailer_download(
            media,
            _profile_id,
            t_path,
            video_info=infos_by_path.get(t_path),
            video_type=_type_value,
            unless_tracked=True,
        )
        if not recorded or not is_trailer_type(_type_value):
            continue
        event_manager.track_trailer_detected(
            media_id=media.id,
            source=source,
            source_detail="FilesScan",
        )

    # Downloads whose file no longer exists on disk (renamed matches excluded)
    missing_count = 0
    for download in missing_downloads:
        if download.id in claimed_ids:
            continue
        if not os.path.exists(download.path):
            missing_count += 1
            logger.info(
                f"The trailer file for '{media.title}' is gone from disk."
                f" Trailarr recorded the deletion. Path: '{download.path}'.",
                **logger.media(media.id),
            )
            download_manager.mark_as_deleted(download.id)
            event_manager.track_trailer_deleted(
                media_id=media.id,
                reason="file_not_found",
                source=source,
                source_detail="FilesScan",
            )

    # --- Pass 4: in-place content-change detection for exact-path matches.
    # Cheap ctime pre-check (reusing the folder-change helper) gates the
    # expensive hash — zero extra cost in the common "nothing changed" case.
    modified_count = 0
    for t_path in trailer_paths:
        download = downloads_by_path.get(t_path)
        if download is None:
            continue
        try:
            ctime = os.stat(t_path).st_ctime
        except OSError:
            continue
        if _ctime_matches_stored(ctime, download.updated_at):
            continue  # unchanged — skip expensive hash
        new_hash = await asyncio.to_thread(compute_file_hash, t_path)
        if new_hash and new_hash != download.file_hash:
            if await reanalyze_trailer_download(download, t_path):
                modified_count += 1
                logger.info(
                    f"The trailer file for '{media.title}' changed on disk."
                    f" Trailarr recorded the change. Path: '{t_path}'.",
                    **logger.media(media.id),
                )
                event_manager.track_trailer_modified(
                    media_id=media.id,
                    old_hash=download.file_hash,
                    new_hash=new_hash,
                    source=source,
                    source_detail="FilesScan",
                )

    # A restored download is a trailer found on disk, so it counts as new.
    return (
        new_count + restored_count,
        missing_count,
        renamed_count,
        modified_count,
    )


async def scan_media_folder(
    media: MediaRead,
    scanner: MediaScanner | None = None,
    user_initiated: bool = True,
) -> tuple[int, int, int, int, int]:
    """Scan the media folder to find media files and trailers \
        and update the database with download records.
    Args:
        media (MediaRead): The media item to scan.
        scanner (MediaScanner | None): Optional scanner instance to use.
        user_initiated (bool): When False, skips scan if folder is unchanged.
    Returns:
        tuple[int, int, int, int, int]: Number of new, missing, renamed,
            content-modified, and disk-unavailable-skipped trailer files.
    """
    if not media.folder_path:
        return 0, 0, 0, 0, 0
    if scanner is None:
        scanner = MediaScanner()
    if not user_initiated and not _has_folder_changed(
        media.folder_path, media.id, scanner.tz
    ):
        return 0, 0, 0, 0, 0
    logger.debug(
        f"Trailarr scans the files of '{media.title}'. Its folder changed.",
        **logger.media(media.id),
    )

    all_downloads = [d for d in media.downloads if d.file_exists]
    files_info = await scanner.get_folder_files(media.folder_path, media.id)
    trailer_paths = (
        scanner.get_trailer_paths(files_info) if files_info else set()
    )

    # Guard: only pay for the reachability check at the moment a scan is
    # about to conclude "no trailers found" for a media that previously had
    # recorded downloads — the exact moment a disconnected network drive
    # would otherwise look identical to a genuine mass-deletion. Zero extra
    # cost in the common case (trailers still found, or nothing to lose).
    if not trailer_paths and all_downloads and not _is_disk_available(
        media.folder_path
    ):
        # TODO: once the planned "Issues" section exists, raise an issue
        # here to surface this to the user instead of only logging it.
        logger.error(
            f"Trailarr cannot reach the storage of '{media.title}' at "
            f"'{media.folder_path}'. Trailarr skips this scan, so that it "
            "does not mark the trailers as missing. It tries again at the "
            "next scan. If this is a network drive, check the "
            "connection.",
            **logger.media(media.id),
        )
        return 0, 0, 0, 0, 1

    if not files_info:
        _handle_folder_gone(media)
        return 0, 0, 0, 0, 0

    files_manager.update(media, files_info)

    disk_media_exists = await scanner.check_media_exists(files_info)
    if disk_media_exists != media.media_exists:
        media_manager.update_media_exists(media.id, disk_media_exists)

    source = EventSource.USER if user_initiated else EventSource.SYSTEM
    new, missing, renamed, modified = await _process_trailer_changes(
        media, trailer_paths, all_downloads, source
    )
    return new, missing, renamed, modified, 0


async def scan_all_media_folders(
    stop_event: threading.Event | None = None,
) -> None:
    """Scan the disk for all media folders to find media files and trailers \
        and update the database with download records."""
    logger.info("Trailarr scans the disk for media files and trailers.")

    force_full_scan = app_settings.files_full_scan
    if force_full_scan:
        logger.info(
            "FILES_FULL_SCAN is on. Trailarr scans every folder, and does"
            " not check first whether a folder changed."
        )

    # Get all media items
    all_media = media_manager.read_all_generator

    # Get a FolderScan instance
    scanner = MediaScanner()

    # Scan each media item's folder to find files
    media_count = 0
    new_trailers = 0
    missing_trailers = 0
    renamed_trailers = 0
    modified_trailers = 0
    unavailable_count = 0
    for media in all_media():
        if stop_event and stop_event.is_set():
            logger.info("Trailarr stopped the disk scan. A stop was requested.")
            return

        try:
            media_count += 1
            new, missing, renamed, modified, unavailable = await scan_media_folder(
                media, scanner, user_initiated=force_full_scan
            )
            new_trailers += new
            missing_trailers += missing
            renamed_trailers += renamed
            modified_trailers += modified
            unavailable_count += unavailable
        except JobCancelledError:
            # A stop ends the scan. The scheduler records the job as
            # cancelled, not as completed with one folder in error.
            raise
        except Exception as e:
            logger.error(
                f"Trailarr could not scan the folder of '{media.title}': {e}",
                **logger.media(media.id),
            )

    # Auto-reset so the optimisation resumes on future scans
    if force_full_scan:
        app_settings.files_full_scan = False
        logger.info("Trailarr set FILES_FULL_SCAN back to off. The full scan is done.")

    logger.info(
        "Trailarr finished the disk scan. "
        f"It scanned {media_count} media items. "
        f"New trailers found: {new_trailers}. "
        f"Missing trailers: {missing_trailers}. "
        f"Renamed trailers: {renamed_trailers}. "
        f"Modified trailers: {modified_trailers}. "
        f"Skipped due to unavailable disk: {unavailable_count}."
    )
    if unavailable_count:
        # TODO: once the planned "Issues" section exists, raise an issue
        # here to surface this to the user instead of only logging it.
        logger.warning(
            f"Trailarr skipped {unavailable_count} media items, because it "
            "could not reach their storage. A disconnected network drive is "
            "the usual cause. The errors above say which items. Trailarr did "
            "not mark any of their trailers as missing."
        )
