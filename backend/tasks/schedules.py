"""Register the background tasks with the scheduler.

Every task has an interval and a first-run delay. The delays are staggered
so that a restart does not run everything at once: the attribution pass
runs at 60 seconds, the disk scan at 480, the download run at 900.
"""

import asyncio
import threading
from typing import Callable

from app_logger import ModuleLogger
from config.logging_context import with_logging_context
from config.settings import app_settings
from database.engine import optimize_database
from database.manager.task_config import (
    create_task_config,
    get_task_config,
    update_task_config,
)
from database.models.task_config import (
    ScheduledTaskConfig,
    ScheduledTaskConfigRead,
)
import database.manager.connection as connection_manager
from database.models.connection import ArrType
from services.trailers.trailers.missing import download_missing_trailers
from tasks import scheduler
from tasks.videos_refresh import refresh_media_videos
from tasks.api_refresh import api_refresh
from tasks.cleanup import delete_old_logs, trailer_cleanup
from tasks.files_scan import scan_all_media_folders
from tasks.startup_passes import run_startup_passes
from tasks.image_refresh import refresh_images
from tasks.plex_trailer_refresh import refresh_plex_trailer_flags
from services.updates.docker_check import check_for_updates
from services import ffmpeg_manager

logger = ModuleLogger("BackgroundTasks")


@with_logging_context
async def _check_for_update(*, job_id: str | None = None):
    """Check for updates to the Docker image."""
    await check_for_updates()


@with_logging_context
async def _update_ffmpeg(
    *, job_id: str | None = None, stop_event: threading.Event | None = None
):
    """Download ffmpeg when it is missing on a direct install, or update
    it when a newer build is published. When ffmpeg is still missing after
    the run, the task runs again in one hour, not after 7 days."""
    await asyncio.to_thread(ffmpeg_manager.update_ffmpeg, stop_event)
    if stop_event is not None and stop_event.is_set():
        return
    if await asyncio.to_thread(ffmpeg_manager.ffmpeg_missing):
        _schedule_ffmpeg_retry()


FFMPEG_RETRY_NAME = "FFmpeg Update (retry)"
FFMPEG_RETRY_DELAY = 3600.0  # 1 hour


def _schedule_ffmpeg_retry() -> None:
    """Run the 'FFmpeg Update' task once more in one hour. Only one retry
    waits at a time."""
    # "active" is a task that waits for its run. The retry that runs now
    # is "running", so it does not count.
    waiting = scheduler.get_all_tasks(
        include_run_once=True, status="active", task_name=FFMPEG_RETRY_NAME
    )
    if waiting:
        return
    scheduler.add_task(
        task_name=FFMPEG_RETRY_NAME,
        func=_update_ffmpeg,
        delay=FFMPEG_RETRY_DELAY,
        run_once=True,
    )
    logger.info(
        "Trailarr has no ffmpeg yet, so it tries the 'FFmpeg Update' task"
        " again in one hour."
    )


@with_logging_context
async def _refresh_api_data(
    *, job_id: str | None = None, stop_event: threading.Event | None = None
):
    """Refreshes data from Arr APIs."""
    await api_refresh(stop_event=stop_event)


@with_logging_context
async def _refresh_images(
    *, job_id: str | None = None, stop_event: threading.Event | None = None
):
    """Refreshes all images in the database."""
    await refresh_images(stop_event=stop_event)


@with_logging_context
async def _scan_all_media_folders(
    *, job_id: str | None = None, stop_event: threading.Event | None = None
):
    """Scans the disk for trailers."""
    await scan_all_media_folders(stop_event=stop_event)


@with_logging_context
async def _cleanup_trailers(
    *, job_id: str | None = None, stop_event: threading.Event | None = None
):
    """Cleanup trailers without audio."""
    await delete_old_logs()
    await trailer_cleanup(stop_event=stop_event)
    # The library changes size over time. Update the statistics that SQLite
    # uses to choose an index (#732).
    await asyncio.to_thread(optimize_database)


@with_logging_context
async def _download_missing_trailers(
    *, job_id: str | None = None, stop_event: threading.Event | None = None
):
    """Download missing trailers."""
    await download_missing_trailers(stop_event=stop_event)


@with_logging_context
async def _refresh_plex_trailer_flags(
    *, job_id: str | None = None, stop_event: threading.Event | None = None
):
    """Refresh the plex_trailer flag for all Plex-linked media items."""
    await refresh_plex_trailer_flags(stop_event=stop_event)


@with_logging_context
async def _run_startup_passes(
    *, job_id: str | None = None, stop_event: threading.Event | None = None
):
    """Run the startup-pass registry (attribution, upgrade guards) in order.
    The download task gates on these completing at least once per database."""
    await run_startup_passes(stop_event=stop_event)


@with_logging_context
async def _refresh_media_videos(
    *, job_id: str | None = None, stop_event: threading.Event | None = None
):
    """Ask TMDB which videos belong to the media items that are waiting for
    a trailer, so the list is ready before a download needs it."""
    await refresh_media_videos(stop_event=stop_event)


# Maps each stable task_key to its handler function.
TASK_REGISTRY: dict[str, Callable] = {
    "api_refresh": _refresh_api_data,
    "image_refresh": _refresh_images,
    "scan_disk": _scan_all_media_folders,
    "update_check": _check_for_update,
    "cleanup": _cleanup_trailers,
    "download_trailers": _download_missing_trailers,
    "plex_trailer_refresh": _refresh_plex_trailer_flags,
    "videos_refresh": _refresh_media_videos,
    "ffmpeg_update": _update_ffmpeg,
}


# Scheduled only on a direct install where Trailarr manages ffmpeg. The
# first run downloads a missing ffmpeg before the first download (900s).
_FFMPEG_UPDATE_DEFAULTS: dict[str, str | float] = {
    "task_key": "ffmpeg_update",
    "task_name": "FFmpeg Update",
    "interval_seconds": 604800.0,  # 7 days
    "delay_seconds": 60.0,
}


def _build_defaults() -> list[dict[str, str | float]]:
    """Return default task config dicts.
    These apply only when a task has no persisted config yet.
    Users change the intervals on the Tasks page."""
    defaults = _base_defaults()
    if ffmpeg_manager.is_managed():
        defaults.append(_FFMPEG_UPDATE_DEFAULTS)
    return defaults


def _base_defaults() -> list[dict[str, str | float]]:
    return [
        {
            "task_key": "api_refresh",
            "task_name": "Arr Data Refresh",
            "interval_seconds": 3600.0,
            "delay_seconds": 30.0,
        },
        {
            "task_key": "update_check",
            "task_name": "Docker Update Check",
            "interval_seconds": 86400.0,
            "delay_seconds": 240.0,
        },
        {
            "task_key": "scan_disk",
            "task_name": "Scan All Media Folders",
            "interval_seconds": 3600.0,
            "delay_seconds": 480.0,
        },
        {
            "task_key": "download_trailers",
            "task_name": "Download Missing Trailers",
            "interval_seconds": 3600.0,
            "delay_seconds": 900.0,
        },
        {
            "task_key": "image_refresh",
            "task_name": "Image Refresh",
            "interval_seconds": 21600.0,
            "delay_seconds": 720.0,
        },
        {
            "task_key": "videos_refresh",
            "task_name": "Refresh Video Lists",
            "interval_seconds": 43200.0,
            "delay_seconds": 600.0,
        },
        {
            "task_key": "cleanup",
            "task_name": "Cleanup Task",
            "interval_seconds": 86400.0,
            "delay_seconds": 14400.0,
        },
    ]


def _get_or_create_config(
    task_key: str, defaults: dict[str, str | float]
) -> ScheduledTaskConfigRead:
    """Load config from DB; create from defaults if not yet persisted."""
    config = get_task_config(task_key)
    if config is None:
        config = create_task_config(ScheduledTaskConfig(**defaults))  # type: ignore
    return config


_PLEX_TRAILER_REFRESH_DEFAULTS: dict[str, str | float] = {
    "task_key": "plex_trailer_refresh",
    "task_name": "Refresh Plex Trailer Flags",
    "interval_seconds": 604800.0,  # 7 days
    "delay_seconds": 600.0,  # 10 minutes on startup
}


def schedule_all_tasks() -> None:
    """Schedule all background tasks, reading intervals from the DB.

    Falls back to hard-coded defaults and seeds the DB for any task
    that has no persisted configuration yet.
    """
    logger.info("Trailarr schedules the background tasks.")
    for defaults in _build_defaults():
        task_key: str = defaults["task_key"]  # type: ignore
        config = _get_or_create_config(task_key, defaults)
        func = TASK_REGISTRY[task_key]
        scheduler.add_task(
            task_name=config.task_name,
            func=func,
            interval=config.interval_seconds,
            delay=config.delay_seconds,
            run_once=False,
        )
        # logger.info(f"Scheduled '{config.task_name}' (key={task_key!r})")

    # Schedule the Plex trailer refresh task only if a Plex connection exists.
    plex_connections = [
        c for c in connection_manager.read_all() if c.arr_type == ArrType.PLEX
    ]
    if plex_connections:
        config = _get_or_create_config(
            "plex_trailer_refresh", _PLEX_TRAILER_REFRESH_DEFAULTS
        )
        scheduler.add_task(
            task_name=config.task_name,
            func=TASK_REGISTRY["plex_trailer_refresh"],
            interval=config.interval_seconds,
            delay=config.delay_seconds,
            run_once=False,
        )
        logger.info("Trailarr scheduled the task 'Refresh Plex Trailer Flags'.")

    # Startup passes (registry in tasks/startup_passes.py): attribution
    # + flag healing, and the pre-download full-scan upgrade guard. Ordered,
    # completion-recorded per database, and the download task refuses to run
    # until the required passes are recorded — this is what makes
    # version-skipping upgrades safe. Runs before the first disk scan (480s)
    # and download task (900s).
    scheduler.add_task(
        task_name="Startup Passes",
        func=_run_startup_passes,
        delay=60.0,
        run_once=True,
    )

    logger.info("Trailarr scheduled every background task.")


def ensure_plex_trailer_refresh_scheduled(
    delay_seconds: float = 180.0,
) -> None:
    """Register or trigger the plex_trailer_refresh task when a Plex connection is added.

    Uses the scheduler as the source of truth: if the recurring weekly job is not
    in the scheduler (first connection or post-restart gap), it is registered now.
    If already scheduled, a one-shot run is triggered for the newly added connection.
    """
    func = TASK_REGISTRY["plex_trailer_refresh"]
    config = _get_or_create_config("plex_trailer_refresh", _PLEX_TRAILER_REFRESH_DEFAULTS)

    all_tasks = scheduler.get_all_tasks(include_run_once=False)
    is_scheduled = any(t.task_name == config.task_name for t in all_tasks)

    if not is_scheduled:
        scheduler.add_task(
            task_name=config.task_name,
            func=func,
            interval=config.interval_seconds,
            delay=delay_seconds,
            run_once=False,
        )
        logger.info(
            "Trailarr registered the task 'Refresh Plex Trailer Flags'."
            f" It runs first in {delay_seconds} seconds."
        )
    else:
        scheduler.add_task(
            task_name="Refresh Plex Trailer Flags (triggered)",
            func=func,
            delay=delay_seconds,
            run_once=True,
        )
        logger.info(
            "Trailarr will run 'Refresh Plex Trailer Flags' once in"
            f" {delay_seconds} seconds."
        )


def reschedule_task(
    task_key: str,
    task_id: str,
    task_name: str,
    interval_seconds: float,
    delay_seconds: float,
) -> ScheduledTaskConfigRead:
    """Persist updated config and replace the live quiv task.

    Removes the old quiv task by its current name, then immediately
    re-registers it with the new parameters so the change takes effect
    without a restart.

    Returns the updated :class:`ScheduledTaskConfigRead`.
    """
    current = get_task_config(task_key)
    if current is None:
        raise ValueError(f"Unknown task_key: {task_key!r}")

    old_name = current.task_name
    updated = update_task_config(
        task_key, task_name, interval_seconds, delay_seconds
    )

    scheduler.remove_task(task_id)
    func = TASK_REGISTRY[task_key]
    scheduler.add_task(
        task_name=updated.task_name,
        func=func,
        interval=updated.interval_seconds,
        delay=updated.delay_seconds,
        run_once=False,
    )
    logger.info(
        f"Trailarr scheduled the task '{old_name}' again with the name"
        f" '{updated.task_name}' (key={task_key!r})."
    )
    return updated


def run_task_now(task_id: str) -> str:
    """Run a scheduled task immediately.

    Args:
        task_id (str): The quiv task ID.
    Returns:
        str: Confirmation message.
    """
    if not task_id:
        return "Unable to trigger task, 'task_id' not provided!"
    scheduler.run_task_immediately(task_id)
    return f"'{task_id}' Task triggered successfully!"
