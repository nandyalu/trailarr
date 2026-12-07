"""Find the media items that still need a trailer, and download them.

For each media item, this module works out which profiles match, which of
those are already satisfied, and which are in backoff after a failure. What
is left is downloaded.

A media item whose storage is unreachable is skipped rather than failed. A
failure would count as an attempt and push the item into backoff for a
problem that is not its own.
"""

import os
import threading
from datetime import datetime, timedelta, timezone
from contextlib import closing
from dataclasses import dataclass

from quiv import JobCancelledError

from app_logger import ModuleLogger
from config.settings import app_settings
from database.manager import trailerprofile
import database.manager.download as download_manager
import database.manager.downloadattempt as attempt_manager
import database.manager.event as event_manager
import database.manager.media as media_manager
import database.manager.mediavideo as video_manager
from database.models.download import DownloadRead, is_unknown_video
from database.models.downloadattempt import (
    DownloadAttemptRead,
    is_eligible,
    next_eligible_at,
)
from database.models.media import MediaRead
from database.models.trailerprofile import TrailerProfileRead
from database.models.video_type import video_type_label
from services.profiles import find_matching_profiles
from services.satisfaction import (
    ProfileUnit,
    evaluate_satisfaction,
    needs_videos,
)
from services.trailers.trailers.pending import read_known_videos
from services.trailers import trailer as trailer_downloader
from services.tmdb.refresh import TMDBRefresher
from services.trailers.trailers import utils
from services.files.files_handler import FilesHandler, is_disk_available
from services.files.restore import (
    restore_candidates,
    restore_returned_files,
)
from tasks.startup_passes import downloads_ready
from exceptions import DownloadFailedError, ItemNotFoundError
from utils.error_classify import error_text

logger = ModuleLogger("TrailerDownloadTasks")


@dataclass(frozen=True)
class _WorkItem:
    """Identify media and the units proposed by one sweep. A unit key is
    (profile id, season); the season is None for a profile that is not
    per-season."""

    media_id: int
    unit_keys: frozenset[tuple[int, int | None]]


def _is_valid_media(
    db_media: MediaRead,
    check_folder: bool = True,
) -> bool:
    """Check if a media item is valid for downloading."""
    if check_folder:
        if db_media.folder_path is None:
            logger.info(
                f"Trailarr skips '{db_media.title}'. It has no folder path.",
                **logger.media(db_media.id),
            )
            event_manager.track_download_skipped(
                media_id=db_media.id,
                skip_reason="Missing folder path",
                source_detail="DownloadMissingTrailers",
            )
            return False

        if not FilesHandler.check_folder_exists(db_media.folder_path):
            # Distinguish "folder genuinely missing" from "the storage
            # backing it is unreachable" (disconnected network mount) —
            # an offline drive must not be treated like a normal missing
            # folder, and must never lead to writes into a dead mount.
            if not is_disk_available(db_media.folder_path):
                logger.info(
                    f"Trailarr skips '{db_media.title}'. It cannot reach the storage"
                    " of the media folder.",
                    **logger.media(db_media.id),
                )
                event_manager.track_download_skipped(
                    media_id=db_media.id,
                    skip_reason="Storage unreachable",
                    source_detail="DownloadMissingTrailers",
                )
                return False
            # The storage is reachable, so the folder is genuinely
            # missing. Create it when the user asked for that; otherwise
            # skip as before.
            if app_settings.create_missing_folders:
                if FilesHandler.create_folder(db_media.folder_path):
                    logger.info(
                        f"Trailarr created the missing folder for '{db_media.title}':"
                        f" '{db_media.folder_path}'.",
                        **logger.media(db_media.id),
                    )
                    return True
                logger.info(
                    f"Trailarr skips '{db_media.title}'. It could not create the"
                    " missing folder.",
                    **logger.media(db_media.id),
                )
                event_manager.track_download_skipped(
                    media_id=db_media.id,
                    skip_reason="Could not create folder",
                    source_detail="DownloadMissingTrailers",
                )
                return False
            logger.info(
                f"Trailarr skips '{db_media.title}'. Its folder does not exist.",
                **logger.media(db_media.id),
            )
            event_manager.track_download_skipped(
                media_id=db_media.id,
                skip_reason="Folder does not exist",
                source_detail="DownloadMissingTrailers",
            )
            return False

        # Folder exists — confirm it is actually readable. A stale handle
        # on a half-dead network mount can pass the isdir check but fail
        # on first read; downloading would then fail mid-write and be
        # recorded as a failed *attempt* (accruing backoff) when the real
        # problem is storage, which must be a skip instead.
        try:
            os.listdir(db_media.folder_path)
        except OSError as exc:
            logger.info(
                f"Trailarr skips '{db_media.title}'. It cannot read the media"
                f" folder ({exc}). The storage may be down.",
                **logger.media(db_media.id),
            )
            event_manager.track_download_skipped(
                media_id=db_media.id,
                skip_reason="Storage unreachable",
                source_detail="DownloadMissingTrailers",
            )
            return False

    if not app_settings.wait_for_media:
        return True

    if not db_media.folder_path:
        logger.info(
            f"Trailarr skips '{db_media.title}'. It has no folder path.",
            **logger.media(db_media.id),
        )
        event_manager.track_download_skipped(
            media_id=db_media.id,
            skip_reason="Missing media folder path",
            source_detail="DownloadMissingTrailers",
        )
        return False

    if not FilesHandler.check_media_exists(db_media.folder_path):
        logger.info(
            f"Trailarr skips '{db_media.title}'. Its media file does not"
            " exist.",
            **logger.media(db_media.id),
        )
        event_manager.track_download_skipped(
            media_id=db_media.id,
            skip_reason="Media file not found",
            source_detail="DownloadMissingTrailers",
        )
        return False

    return True


def _apply_claims(
    media: MediaRead,
    claims: list[tuple[int, int]],
    profiles_by_id: dict[int, TrailerProfileRead],
) -> None:
    """Attribute unattributed existing downloads to the matching profiles
    that would otherwise download again (satisfaction rule claims)."""
    for download_id, profile_id in claims:
        download_manager.update_profile_id(download_id, profile_id)
        profile = profiles_by_id.get(profile_id)
        _name = (
            profile.customfilter.filter_name if profile else str(profile_id)
        )
        logger.info(
            f"'{media.title}' already has a trailer from download"
            f" {download_id}. Trailarr assigned it to profile '{_name}'"
            " and did not download it again.",
            **logger.media(media.id),
        )


def _filter_backoff_eligible(
    media: MediaRead,
    units: list[ProfileUnit],
    attempts: dict[tuple[int, str], DownloadAttemptRead] | None = None,
) -> list[ProfileUnit]:
    """Drop the units whose (media, profile, unit) key is still backing off
    after previous failed download attempts. `attempts` is keyed by
    (profile id, unit)."""
    if not units:
        return []
    if attempts is None:
        attempts = {
            (a.profile_id, a.unit): a
            for a in attempt_manager.read_for_media(media.id)
        }
    eligible: list[ProfileUnit] = []
    for unit in units:
        attempt = attempts.get((unit.profile.id, unit.unit))  # type: ignore[arg-type]
        if is_eligible(attempt):
            eligible.append(unit)
        else:
            assert attempt is not None
            logger.debug(
                f"Trailarr waits before it tries '{media.title}' again with the"
                f" profile {unit.profile.id} ({unit.unit})."
                f" {attempt.attempt_count} attempts have failed. The next"
                f" attempt is at {next_eligible_at(attempt)}.",
                **logger.media(media.id),
            )
    return eligible


def _build_work_list(
    attempted_units: set[tuple[int, int, int | None]],
    enabled_profiles: list[TrailerProfileRead],
    profiles_by_id: dict[int, TrailerProfileRead],
    stop_event: threading.Event | None = None,
) -> tuple[list[_WorkItem], int]:
    """Build one sweep without holding a database session during downloads.

    The scan walks every monitored row, so it checks the stop event as it
    goes — a run cancelled here must not wait for a whole library."""
    attempts_by_key = {
        (attempt.media_id, attempt.profile_id, attempt.unit): attempt
        for attempt in attempt_manager.read_all()
    }
    videos_needed = needs_videos(enabled_profiles)
    videos_by_media = read_known_videos(enabled_profiles)
    work_items: list[_WorkItem] = []
    scanned_media = 0

    with closing(
        media_manager.read_all_generator(monitored_only=True)
    ) as media_rows:
        for media in media_rows:
            if stop_event and stop_event.is_set():
                break
            scanned_media += 1
            matching_profiles = find_matching_profiles(media, enabled_profiles)
            if not matching_profiles:
                continue
            # An item with no rows gets an empty list, not None: an empty
            # list is an answer, and None would leave the item undecided.
            videos = (
                videos_by_media.get(media.id, []) if videos_needed else None
            )
            result = evaluate_satisfaction(media, matching_profiles, videos)
            if result.claims:
                # Claims write to the database. A row deleted by a
                # concurrent Arr refresh must cost this media item, not
                # the whole run.
                try:
                    _apply_claims(media, result.claims, profiles_by_id)
                except Exception:
                    logger.exception(
                        "Trailarr could not attribute the existing downloads"
                        f" of '{media.title}'.",
                        **logger.media(media.id),
                    )
            attempts = {
                (unit.profile.id, unit.unit): attempts_by_key[
                    (media.id, unit.profile.id, unit.unit)
                ]
                for unit in result.units
                if unit.profile.id is not None
                and (media.id, unit.profile.id, unit.unit) in attempts_by_key
            }
            eligible_units = _filter_backoff_eligible(
                media, result.units, attempts  # type: ignore[arg-type]
            )
            unit_keys = frozenset(
                unit.key
                for unit in eligible_units
                if unit.profile.id is not None
                and (media.id, *unit.key) not in attempted_units
            )
            if unit_keys:
                work_items.append(_WorkItem(media.id, unit_keys))

    return work_items, scanned_media


async def _read_current_eligible_profiles(
    media_id: int,
    refresher: TMDBRefresher | None = None,
    waiting: set[tuple[int, int, int | None]] | None = None,
) -> tuple[MediaRead, list[ProfileUnit]]:
    """Re-read media and profiles before deciding what to download.

    Returns the media item and its units that are unsatisfied, not waiting
    for TMDB, and not backing off.

    Args:
        media_id (int): The media item.
        refresher (TMDBRefresher | None): The TMDB client of this run.
            With one, a stale video list is refreshed before the known
            videos decide anything.
    """
    media = media_manager.read(media_id)
    if not media.monitor:
        return media, []

    all_profiles = trailerprofile.get_trailerprofiles()
    enabled_profiles = [profile for profile in all_profiles if profile.enabled]
    matching_profiles = find_matching_profiles(media, enabled_profiles)
    videos = None
    if needs_videos(matching_profiles):
        # The known videos decide whether a profile waits for TMDB (W3)
        # or upgrades. A stale list would drop a profile from this run
        # on an old answer, so the list is refreshed first. The refresh
        # marks the item fresh, so `_process_single_media_item` does not
        # ask TMDB a second time for the same item.
        if refresher is not None:
            await refresh_videos_if_stale(media, refresher)
        videos = video_manager.read_candidates(
            media.id, video_type=None, any_season=True
        )
    result = evaluate_satisfaction(media, matching_profiles, videos)
    # The last check before a download: a deleted download whose file is
    # on disk again counts again, so the profile may need no download. A
    # network share can come back between two runs of the Cleanup Task
    # (#733). The item is read again even when this restored nothing: the
    # Cleanup Task or the disk scan can restore the same row in the
    # meantime, and this item is then out of date. A restore cannot change
    # the matching profiles: a profile filter cannot use download fields.
    if result.unsatisfied and restore_candidates(media):
        await restore_returned_files(
            media, "DownloadMissingTrailers", search_folder=True
        )
        media = media_manager.read(media_id)
        result = evaluate_satisfaction(media, matching_profiles, videos)
    if result.claims:
        profiles_by_id = {
            profile.id: profile
            for profile in all_profiles
            if profile.id is not None
        }
        # Guarded separately so that an ItemNotFoundError raised by a claim
        # write is never mistaken for "this media item is gone".
        try:
            _apply_claims(media, result.claims, profiles_by_id)
        except Exception:
            logger.exception(
                "Trailarr could not attribute the existing downloads of"
                f" '{media.title}'.",
                **logger.media(media.id),
            )
    # W3: a profile that cannot search and has no known video of its type
    # waits for TMDB. It is not attempted, so it never fails or backs off.
    awaiting = {
        (d.profile_id, d.season) for d in result.details if d.awaiting_tmdb
    }
    unsatisfied = []
    for unit in result.units:
        if unit.key in awaiting:
            # DEBUG, not INFO: a per-season profile can have many waiting
            # seasons, and this runs for each of them on every run (H21).
            # The run logs one INFO line with the total.
            logger.debug(
                f"The profile '{unit.profile.customfilter.filter_name}' waits"
                f" for TMDB to list a video for '{media.title}'. Trailarr"
                " does not search YouTube for it.",
                **logger.media(media.id),
            )
            if waiting is not None:
                waiting.add((media.id, *unit.key))
            continue
        unsatisfied.append(unit)
    return media, _filter_backoff_eligible(media, unsatisfied)


_PREVIEW_LOG_LIMIT = 25


async def _run_preview_pass() -> None:
    """Downloads disabled: publish the would-download list instead.

    Uses the same library-wide pending computation as GET /media/pending,
    which itself reuses the task's exact satisfaction rule — the preview is
    the real work list, not an estimate."""
    from api.v1.websockets import ws_manager
    from services.trailers.trailers.pending import compute_library_pending

    summary = compute_library_pending(limit=1000)
    would_download = [i for i in summary.items if i.reason == "pending"]
    for item in would_download[:_PREVIEW_LOG_LIMIT]:
        if item.upgrade:
            # The item has a trailer. "Would download" read as if it had
            # none, and the page says "would replace" for the same item.
            logger.info(
                f"Preview: Trailarr would replace the video of"
                f" '{item.title}' with a TMDB video, with the profile"
                f" '{item.profile_name}'.",
                **logger.media(item.media_id),
            )
            continue
        logger.info(
            f"Preview: Trailarr would download '{item.title}' with the"
            f" profile '{item.profile_name}'.",
            **logger.media(item.media_id),
        )
    if len(would_download) > _PREVIEW_LOG_LIMIT:
        logger.info(
            f"Preview: and {len(would_download) - _PREVIEW_LOG_LIMIT} more."
            " The pending downloads view lists them all."
        )
    replacements = sum(1 for item in would_download if item.upgrade)
    msg = (
        f"Preview mode: {summary.pending_pairs} trailer(s) across"
        f" {summary.total_media} media item(s) would be downloaded"
    )
    if replacements:
        msg += f", {replacements} of them to replace a trailer"
    msg += (
        f" ({summary.backoff_pairs} backing off). Enable downloads in"
        " settings to perform them."
    )
    logger.info(msg)
    await ws_manager.broadcast(msg, "Info", reload="none")


async def download_missing_trailers(
    stop_event: threading.Event | None = None,
) -> None:
    """Download missing trailers for monitored media items.

    Phase 2 engine: downloads are decided per profile from download records
    (see services/satisfaction.py), never from the legacy mirror
    flags (removed in Phase 5). Failed downloads back off exponentially per (media, profile).
    """
    # Exit if monitoring is disabled
    if not app_settings.monitor_enabled:
        logger.warning(
            "Monitoring is off. Trailarr does not download any trailer."
        )
        return

    # Upgrade guard: required startup passes (attribution, full-scan check)
    # must have completed on this database before downloads may run —
    # protects version-skipping upgrades from mass re-downloads.
    if not downloads_ready():
        logger.warning(
            "The startup passes are not complete. Trailarr does not download"
            " now. It downloads after the passes finish."
        )
        return

    # Preview mode (Phase 3): compute and publish what this run WOULD do,
    # download nothing. Gates ONLY the scheduled downloads — scans, syncs
    # and attribution keep running, and manual downloads still work.
    if not app_settings.downloads_enabled:
        await _run_preview_pass()
        return

    # One TMDB client for the whole run: it caches the answers, and it
    # remembers a refused key so that one bad key costs one call and not
    # one per media item.
    refresher = TMDBRefresher()
    if refresher.enabled:
        logger.info(
            "Trailarr asks TMDB which videos belong to a media item before"
            " it searches YouTube."
        )

    # Prune attempt rows for profiles that no longer exist (lazy cleanup)
    all_profiles = trailerprofile.get_trailerprofiles()
    valid_ids = {p.id for p in all_profiles if p.id is not None}
    pruned = attempt_manager.prune_for_missing_profiles(valid_ids)
    if pruned:
        logger.info(
            f"Trailarr removed {pruned} download attempt records. Their"
            " profiles no longer exist."
        )

    scanned_media = 0
    attempted_downloads = 0
    successful_downloads = 0
    skipped_items = 0
    # (media id, profile id, season) of each unit that this run proposed.
    attempted_units: set[tuple[int, int, int | None]] = set()
    # Units that wait for TMDB, for one summary line at the end (H21).
    waiting_units: set[tuple[int, int, int | None]] = set()

    while True:
        if stop_event and stop_event.is_set():
            logger.info(
                "Trailarr stopped the download of the missing trailers. A stop"
                " was requested."
            )
            return

        trailer_profiles = trailerprofile.get_trailerprofiles()

        if not trailer_profiles:
            logger.warning(
                "There are no trailer profiles. Trailarr does not download any"
                " trailer."
            )
            return

        enabled_profiles = [p for p in trailer_profiles if p.enabled]

        if not enabled_profiles:
            logger.warning(
                "No trailer profile is enabled. Trailarr does not download any"
                " trailer."
            )
            return

        # All profiles (incl. disabled) — used for claim logging; download
        # ownership is about identity, not activity: a disabled profile's
        # downloads still satisfy it.
        profiles_by_id = {
            p.id: p for p in trailer_profiles if p.id is not None
        }
        work_items, sweep_scanned = _build_work_list(
            attempted_units,
            enabled_profiles,
            profiles_by_id,
            stop_event=stop_event,
        )
        scanned_media += sweep_scanned
        if stop_event and stop_event.is_set():
            logger.info(
                "Stop event set, terminating download of missing trailers."
            )
            return
        if not work_items:
            logger.info("There are no more media items to examine.")
            break

        for work_item in work_items:
            if stop_event and stop_event.is_set():
                logger.info(
                    "Trailarr stopped the download of the missing trailers. A stop"
                    " was requested."
                )
                return

            attempted_units.update(
                (work_item.media_id, *key) for key in work_item.unit_keys
            )

            try:
                media, current_units = (
                    await _read_current_eligible_profiles(
                        work_item.media_id, refresher, waiting_units
                    )
                )
            except ItemNotFoundError:
                skipped_items += len(work_item.unit_keys)
                logger.info(
                    "Trailarr skipped a media item. It is no longer in the"
                    " database.",
                    **logger.media(work_item.media_id),
                )
                continue
            except JobCancelledError:
                # The job was cancelled. Let it reach the scheduler.
                raise
            except Exception:
                skipped_items += len(work_item.unit_keys)
                logger.exception(
                    "Trailarr could not re-check a media item before its"
                    " download.",
                    **logger.media(work_item.media_id),
                )
                continue

            current_keys = {
                unit.key
                for unit in current_units
                if unit.profile.id is not None
            }
            skipped_items += len(work_item.unit_keys.difference(current_keys))
            units_to_process = [
                unit
                for unit in current_units
                if unit.profile.id is not None
                and (
                    unit.key in work_item.unit_keys
                    or (media.id, *unit.key) not in attempted_units
                )
            ]
            attempted_units.update(
                (media.id, *unit.key) for unit in units_to_process
            )
            if not units_to_process:
                continue

            # One call for the whole media item, with every unit it still
            # needs. Calling once per unit would re-run the folder and
            # storage checks — and their skip events — once per unit.
            try:
                downloads, skips, attempts = await _process_single_media_item(
                    media,
                    units_to_process,
                    attempted_downloads,
                    stop_event=stop_event,
                    refresher=refresher,
                )
                successful_downloads += downloads
                skipped_items += skips
                attempted_downloads += attempts
            except JobCancelledError:
                # The job was cancelled. Let it reach the scheduler.
                raise
            except Exception:
                logger.exception(
                    f"Trailarr could not process media '{media.title}'.",
                    **logger.media(media.id),
                )

    if waiting_units:
        logger.info(
            f"{len(waiting_units)} profile items wait for TMDB to list a"
            " video. Trailarr does not search YouTube for them. It downloads"
            " each one when TMDB lists a video for it."
        )
    logger.info(
        "Trailarr finished the missing-trailer task. It scanned"
        f" {scanned_media} media rows, attempted {attempted_downloads}"
        f" downloads, downloaded {successful_downloads} videos, and"
        f" skipped {skipped_items} profile items."
    )


async def _process_single_media_item(
    media: MediaRead,
    units: list[ProfileUnit],
    total_processed: int = 0,
    stop_event: threading.Event | None = None,
    refresher: TMDBRefresher | None = None,
) -> tuple[int, int, int]:
    """Download trailers for a media item's unsatisfied, backoff-eligible
    units. Successes clear the attempt record; hard failures record one.

    Returns the number of successful downloads, the number of skipped
    units, and the number of units a download was really attempted
    for. Only that last count advances the delay ladder — a validation skip
    never reaches the network, so it must not push the next real download
    further away."""
    logger.info(
        f"Trailarr examines '{media.title}' for videos to download.",
        **logger.media(media.id),
    )
    successful_downloads = 0
    skipped_items = 0
    download_attempts = 0

    # Ask TMDB which videos belong to this item before choosing one, so
    # the resolver has the curated list to pick from. This does nothing
    # when there is no key, when the item has no TMDB id, or when the
    # answer is still fresh.
    if refresher is not None:
        await refresh_videos_if_stale(media, refresher)

    for unit in units:
        profile = unit.profile
        if stop_event and stop_event.is_set():
            logger.info(
                "Trailarr stopped work on this media item. A stop was requested."
            )
            return successful_downloads, skipped_items, download_attempts

        check_folder = profile.custom_folder == "{media_folder}"
        if not _is_valid_media(media, check_folder):
            # Validation skips are NOT failed attempts — no backoff recorded
            return (
                successful_downloads,
                skipped_items + 1,
                download_attempts,
            )

        _profile_name = profile.customfilter.filter_name
        _type_label = video_type_label(profile.video_type).lower()
        if unit.season is not None:
            _type_label += f" of season {unit.season}"
        download_attempted = False
        try:
            logger.info(
                f"Trailarr downloads the {_type_label} for '{media.title}'"
                f" with the profile '{_profile_name}'.",
                **logger.media(media.id),
            )
            download_successful = await trailer_downloader.download_trailer(
                media,
                profile,
                profile.retry_count,
                stop_event=stop_event,
                replace=_downloads_to_replace(media, profile, unit.season),
                season=unit.season,
            )
            if download_successful:
                download_attempted = True
                successful_downloads += 1
                # (attempt record cleared inside download_trailer on success)
                # Phase 4: profiles no longer stop monitoring on success —
                # every unsatisfied matching profile gets its download.
        except JobCancelledError:
            # The job was cancelled, not the download failed: no attempt
            # record, no backoff. Let it reach the scheduler.
            raise
        except (DownloadFailedError, Exception) as e:
            download_attempted = True
            attempt = attempt_manager.record_failure(
                media.id,
                profile.id,
                error_text(e),
                unit=unit.unit,
                # The candidate that this attempt used. `download_trailer`
                # puts it on the error it raises, and the resolver puts it
                # last on the next run so a video that YouTube no longer
                # has does not block the others.
                video_id=getattr(e, "video_id", None),
            )
            logger.warning(
                f"Trailarr could not download the {_type_label} for"
                f" '{media.title}' with the profile '{_profile_name}'. Attempt"
                f" {attempt.attempt_count}.",
                **logger.media(media.id),
            )
            skipped_items += 1
        finally:
            # Count only a real attempt. `download_trailer` returns False
            # without touching the network when Plex already holds the
            # trailer (`skip_if_plex_trailer`) or when the stop event is
            # set. Those must not report a download, and must not advance
            # the delay ladder — the ladder paces network requests, and
            # a skip makes none.
            if download_attempted:
                total_processed += 1
                download_attempts += 1
                await utils.sleep_between_downloads(
                    total_processed, logger, stop_event=stop_event
                )

    _profile_count = len(units)
    _msg = f"Trailarr finished the work on '{media.title}'."
    _msg += f" Downloads: {successful_downloads}/{_profile_count}"
    _msg += f", Skipped: {skipped_items}/{_profile_count}"
    logger.info(_msg)
    return successful_downloads, skipped_items, download_attempts


def _downloads_to_replace(
    media: MediaRead,
    profile: TrailerProfileRead,
    season: int | None = None,
) -> list[DownloadRead]:
    """The trailers that an upgrade of this profile would replace. For a
    season unit, only the downloads of that season.

    An unsatisfied profile that already has a trailer on disk is only
    unsatisfied because `Upgrade To TMDB` wants a better one. The
    downloads are read again here, because a claim made in this pass is
    in the database but not in `media.downloads`.

    A trailer whose video is unknown is left alone unless `Replace Unknown
    Videos` is on. The satisfaction rule keeps such a profile satisfied,
    so this matters when the profile also owns a known trailer that is not
    a TMDB trailer: that one goes, the unknown one stays.
    """
    if not profile.upgrade_to_tmdb:
        return []
    return [
        download
        for download in download_manager.read_by_media_id(media.id)
        if download.file_exists
        and download.profile_id == profile.id
        and (
            not profile.per_season
            or download.season_number == season
        )
        and (
            profile.replace_unknown_videos
            or not is_unknown_video(download.youtube_id)
        )
    ]


# How long an answer from TMDB stays fresh. A curated list changes rarely,
# and a library of 1,700 titles would otherwise ask TMDB 1,700 times a run.
VIDEOS_TTL = timedelta(days=7)


async def refresh_videos_if_stale(
    media: MediaRead, refresher: TMDBRefresher
) -> bool:
    """Ask TMDB about a media item, if the last answer is old enough.

    Args:
        media (MediaRead): The media item about to be examined.
        refresher (TMDBRefresher): The client for this run.

    Returns:
        bool: True when Trailarr asked TMDB.
    """
    if not refresher.enabled:
        return False
    last = media.last_videos_refresh
    if last is not None:
        if last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) - last < VIDEOS_TTL:
            return False
    await refresher.refresh_media(media)
    media_manager.mark_videos_refreshed(media.id)
    # The item in hand is fresh too, so a second call in the same run
    # (the re-check before a download, then the download) is a no-op.
    media.last_videos_refresh = datetime.now(timezone.utc)
    return True
