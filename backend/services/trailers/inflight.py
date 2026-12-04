"""In-memory registry of in-flight trailer downloads (Phase 3).

DOWNLOADING is runtime state, never a stored status: this registry is the
single source of truth for "what is downloading right now". It is exposed
via `GET /api/v1/media/downloading` and pushed over the websocket with
`reload="downloading"`; the frontend overlays it on the computed status.
Being in-memory, it is empty on every boot by construction — a crash
mid-download can never leave a media item stuck in DOWNLOADING.

H27 (#762): only one download runs at a time in the process. A download
holds `download_slot` while yt-dlp, ffprobe, and ffmpeg run. A download
that waits for the slot is QUEUED in this registry, so the UI does not show
it as downloading.
"""

from contextlib import contextmanager
import threading
from typing import Iterator


class InflightRegistry:
    """Thread-safe maps of media_id -> profile_id for in-flight downloads.

    A download is first queued, then downloading. Downloads from different
    jobs (scheduled task, batch, manual) can wait at the same time, so
    entries for different media may coexist. If the same media is
    downloaded concurrently by two paths (manual + task), the later start
    overwrites and the earlier finish clears — the overlay self-corrects on
    the next broadcast; no locking beyond the dict guard.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._in_flight: dict[int, int] = {}
        self._queued: dict[int, int] = {}

    def queue(self, media_id: int, profile_id: int) -> None:
        # A retry queues the media again while the entry of the failed
        # attempt is still there. The retry waits, so it is not downloading.
        with self._lock:
            self._in_flight.pop(media_id, None)
            self._queued[media_id] = profile_id

    def start(self, media_id: int, profile_id: int) -> None:
        with self._lock:
            self._queued.pop(media_id, None)
            self._in_flight[media_id] = profile_id

    def finish(self, media_id: int) -> None:
        with self._lock:
            self._queued.pop(media_id, None)
            self._in_flight.pop(media_id, None)

    def clear(self) -> None:
        with self._lock:
            self._queued.clear()
            self._in_flight.clear()

    def snapshot(self) -> dict[int, int]:
        """The downloads that run now."""
        with self._lock:
            return dict(self._in_flight)

    def queued_snapshot(self) -> dict[int, int]:
        """The downloads that wait for the download slot."""
        with self._lock:
            return dict(self._queued)

    def is_downloading(self, media_id: int) -> bool:
        with self._lock:
            return media_id in self._in_flight


inflight_registry = InflightRegistry()


class DownloadSlot:
    """One download at a time, across all jobs (H27, #762).

    One download needs about 350 MB for yt-dlp and Deno. Each manual
    download is its own scheduler job, so parallel downloads went over the
    memory limit of a container, and the OOM killer stopped Trailarr.

    The scheduler runs each job in its own thread and event loop, so this
    is a `threading.Lock`, not an `asyncio.Lock`.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()

    def is_busy(self) -> bool:
        """True when a download has the slot now."""
        return self._lock.locked()

    @contextmanager
    def hold(
        self, stop_event: threading.Event | None = None
    ) -> Iterator[bool]:
        """Wait for the slot and hold it for the `with` block.

        Gives True when the download has the slot. Gives False, without
        the slot, when the stop event is set during the wait.
        """
        while not self._lock.acquire(timeout=1):
            if stop_event is not None and stop_event.is_set():
                yield False
                return
        try:
            yield True
        finally:
            self._lock.release()


download_slot = DownloadSlot()
