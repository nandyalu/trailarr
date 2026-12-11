"""Phase 3: the in-flight download registry — DOWNLOADING as runtime-only
state (plans/phase-03-dynamic-status.md, design decision 2)."""

import threading
import time

import pytest

from services.trailers.inflight import (
    DownloadSlot,
    InflightRegistry,
    inflight_registry,
)


@pytest.fixture(autouse=True)
def clean_global_registry():
    inflight_registry.clear()
    yield
    inflight_registry.clear()


class TestInflightRegistry:

    def test_start_and_snapshot(self):
        registry = InflightRegistry()
        registry.start(1, 10)
        registry.start(2, 20)
        assert registry.snapshot() == {1: 10, 2: 20}

    def test_finish_removes_entry(self):
        registry = InflightRegistry()
        registry.start(1, 10)
        registry.finish(1, 10)
        assert registry.snapshot() == {}

    def test_finish_is_idempotent(self):
        registry = InflightRegistry()
        registry.finish(999, 1)  # never started — no error
        assert registry.snapshot() == {}

    def test_restart_overwrites_profile(self):
        """Manual + task overlap on the same media: later start wins."""
        registry = InflightRegistry()
        registry.start(1, 10)
        registry.start(1, 20)
        assert registry.snapshot() == {1: 20}

    def test_clear(self):
        registry = InflightRegistry()
        registry.start(1, 10)
        registry.start(2, 20)
        registry.clear()
        assert registry.snapshot() == {}

    def test_is_downloading(self):
        registry = InflightRegistry()
        registry.start(1, 10)
        assert registry.is_downloading(1)
        assert not registry.is_downloading(2)

    def test_one_season_does_not_clear_another(self):
        """#787 re-review: two seasons of one show with the same profile.
        Season 2 queues while season 1 downloads, and the end of season 1
        must not clear the queued season 2."""
        registry = InflightRegistry()
        registry.start(1, 10, 1)
        registry.queue(1, 10, 2)
        assert registry.snapshot() == {1: 10}
        registry.finish(1, 10, 1)
        assert registry.queued_snapshot() == {1: 10}
        registry.start(1, 10, 2)
        assert registry.snapshot() == {1: 10}
        registry.finish(1, 10, 2)
        assert registry.snapshot_all() == ({}, {})

    def test_snapshot_is_a_copy(self):
        registry = InflightRegistry()
        registry.start(1, 10)
        snap = registry.snapshot()
        snap[99] = 99
        assert registry.snapshot() == {1: 10}

    def test_thread_safety_under_concurrent_churn(self):
        registry = InflightRegistry()

        def churn(media_id: int):
            for _ in range(500):
                registry.start(media_id, media_id * 10)
                registry.finish(media_id, media_id * 10)

        threads = [threading.Thread(target=churn, args=(i,)) for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert registry.snapshot() == {}


class TestQueuedDownloads:
    """H27 (#762): a download waits in the queued state for the slot."""

    def test_start_moves_queued_to_downloading(self):
        registry = InflightRegistry()
        registry.queue(1, 10)
        assert registry.queued_snapshot() == {1: 10}
        assert registry.snapshot() == {}
        registry.start(1, 10)
        assert registry.queued_snapshot() == {}
        assert registry.snapshot() == {1: 10}

    def test_a_retry_is_queued_not_downloading(self):
        """A failed attempt retries while its own entry is still there.
        The retry waits for the slot, so the media must show as queued."""
        registry = InflightRegistry()
        registry.queue(1, 10)
        registry.start(1, 10)
        registry.queue(1, 10)  # the retry
        assert registry.snapshot() == {}
        assert registry.queued_snapshot() == {1: 10}

    def test_finish_clears_a_queued_download(self):
        registry = InflightRegistry()
        registry.queue(1, 10)
        registry.finish(1, 10)
        assert registry.queued_snapshot() == {}

    def test_jobs_for_one_media_keep_their_own_entries(self):
        """PR #779 review: a trailer downloads while a featurette of the
        same media waits. Neither job removes the entry of the other."""
        registry = InflightRegistry()
        registry.queue(1, 10)
        registry.start(1, 10)  # trailer downloads
        registry.queue(1, 20)  # featurette waits
        assert registry.snapshot_all() == ({1: 10}, {1: 20})
        registry.finish(1, 10)  # trailer done
        assert registry.snapshot_all() == ({}, {1: 20})
        registry.start(1, 20)
        registry.finish(1, 10)  # a late finish of the trailer job
        assert registry.snapshot() == {1: 20}


class TestDownloadSlot:

    def test_one_download_at_a_time_across_threads(self):
        """Each scheduler job runs in its own thread. Only one may hold
        the slot at a time."""
        slot = DownloadSlot()
        guard = threading.Lock()
        running = 0
        peak = 0

        def download():
            nonlocal running, peak
            with slot.hold() as has_slot:
                assert has_slot
                with guard:
                    running += 1
                    peak = max(peak, running)
                time.sleep(0.01)
                with guard:
                    running -= 1

        threads = [threading.Thread(target=download) for _ in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert peak == 1
        assert not slot.is_busy()

    def test_stop_during_the_wait_gives_no_slot(self):
        slot = DownloadSlot()
        stop_event = threading.Event()
        stop_event.set()
        with slot.hold():
            with slot.hold(stop_event) as has_slot:
                assert has_slot is False
            assert slot.is_busy()
        assert not slot.is_busy()

    def test_a_stop_that_is_set_never_takes_a_free_slot(self):
        slot = DownloadSlot()
        stop_event = threading.Event()
        stop_event.set()
        with slot.hold(stop_event) as has_slot:
            assert has_slot is False
            assert not slot.is_busy()

    def test_an_error_gives_the_slot_back(self):
        slot = DownloadSlot()
        with pytest.raises(RuntimeError):
            with slot.hold():
                raise RuntimeError("yt-dlp failed")
        assert not slot.is_busy()


class TestDownloadingEndpoint:

    @pytest.mark.asyncio
    async def test_returns_inflight_pairs(self):
        from api.v1.media import get_downloading

        inflight_registry.start(5, 3)
        result = await get_downloading()
        assert [(r.media_id, r.profile_id) for r in result] == [(5, 3)]

    @pytest.mark.asyncio
    async def test_marks_queued_downloads(self):
        from api.v1.media import get_downloading

        inflight_registry.start(5, 3)
        inflight_registry.queue(6, 3)
        result = await get_downloading()
        assert [(r.media_id, r.queued) for r in result] == [
            (5, False),
            (6, True),
        ]

    @pytest.mark.asyncio
    async def test_empty_when_nothing_in_flight(self):
        """W2: zero in-flight downloads returns an empty list, not an error."""
        from api.v1.media import get_downloading

        assert await get_downloading() == []
