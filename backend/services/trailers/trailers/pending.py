"""Pending-downloads reconciliation view (Phase 3, design decision 3).

THE single source of truth shared by the download task and the UI: which
profiles match a media item, which are satisfied by which download, which
are pending, and which are backing off. It reuses the exact Phase-2
satisfaction helper (services/satisfaction.py) — never a parallel
reimplementation — and performs no writes: claims the task would apply are
reported as satisfied-via-claim, not persisted.
"""

import threading
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime

from pydantic import BaseModel

import database.manager.downloadattempt as attempt_manager
import database.manager.media as media_manager
import database.manager.mediavideo as video_manager
from database.manager import trailerprofile
from database.models.downloadattempt import (
    DownloadAttemptRead,
    is_eligible,
    next_eligible_at,
    unit_key,
)
from database.models.media import MediaRead
from database.models.mediavideo import MediaVideoRead
from database.models.trailerprofile import TrailerProfileRead
from exceptions import ItemNotFoundError
from services.profiles import find_matching_profiles, read_tags_if_needed
from services.trailers.resolver import upgrade_enabled
from services.satisfaction import (
    ProfileSatisfaction,
    ProfileUnit,
    SatisfactionResult,
    UpgradeState,
    evaluate_satisfaction,
    needs_videos,
)


class MediaPendingSeason(BaseModel):
    """One season of a per-season profile in the matrix (Phase 10)."""

    season: int
    satisfied: bool
    satisfied_by: int | None  # download id
    satisfied_via: str | None  # "own_download" | "claim"
    pending: bool
    upgrade: bool = False
    upgrade_state: UpgradeState | None = None
    backing_off: bool
    attempt_count: int
    last_error: str | None
    next_eligible_at: datetime | None


class MediaPendingProfile(BaseModel):
    """One row of the per-media profile matrix."""

    profile_id: int
    profile_name: str
    enabled: bool
    matches: bool
    satisfied: bool
    satisfied_by: int | None  # download id
    satisfied_via: str | None  # "own_download" | "claim"
    pending: bool
    # Pending only because `Upgrade To TMDB` replaces the trailer.
    upgrade: bool = False
    # Why the upgrade replaces the trailer, or why it keeps it. None when
    # the upgrade is off or inert.
    upgrade_state: UpgradeState | None = None
    backing_off: bool
    attempt_count: int
    last_error: str | None
    next_eligible_at: datetime | None
    # The seasons of a per-season profile that matches, in order. The
    # row above shows the first pending season. Empty for any other
    # profile.
    seasons: list[MediaPendingSeason] = []


class MediaPendingView(BaseModel):
    media_id: int
    monitor: bool
    # Whether the item has a TMDB id, and whether Trailarr has asked TMDB
    # about it. An upgrade that waits for TMDB reads differently in each
    # case, and the page says which.
    has_tmdb_id: bool = True
    tmdb_asked: bool = True
    profiles: list[MediaPendingProfile]


class PendingSummaryItem(BaseModel):
    """One (media, profile, season) unit the download task would act on."""

    media_id: int
    title: str
    is_movie: bool
    profile_id: int
    profile_name: str
    # The season of the unit, for a per-season profile (Phase 10).
    season: int | None = None
    reason: str  # "pending" | "backoff"
    # A profile that waits for TMDB (W3: no known video suits it, and it
    # cannot search) is not in the list: the download task does not act
    # on it. `media_awaiting_tmdb` feeds those to the refresh task.
    # The trailer is on disk, and the download replaces it with a TMDB one.
    upgrade: bool = False
    # Why the download replaces the trailer, when it does.
    upgrade_state: UpgradeState | None = None
    next_eligible_at: datetime | None


class PendingSummary(BaseModel):
    """Library-wide preview of the download task's work list."""

    total_media: int
    pending_pairs: int
    backoff_pairs: int
    items: list[PendingSummaryItem]
    limit: int
    offset: int


def _profile_name(profile: TrailerProfileRead) -> str:
    return profile.customfilter.filter_name


def read_known_videos(
    profiles: list[TrailerProfileRead],
) -> dict[int, list[MediaVideoRead]]:
    """The known videos per media id, for a library-wide pass.

    Only a profile with `Upgrade To TMDB` on, or with `Search
    YouTube` off, reads them (`needs_videos`), so a library with no such
    profile makes no query at all.
    """
    if not needs_videos(profiles):
        return {}
    return video_manager.read_candidates_by_media()


def _first_details(
    details: list[ProfileSatisfaction],
) -> dict[int, ProfileSatisfaction]:
    """One detail per profile: its first unsatisfied unit, else its first
    unit. A profile that is not per-season has one unit."""
    first: dict[int, ProfileSatisfaction] = {}
    for detail in details:
        current = first.get(detail.profile_id)
        if current is None or (current.satisfied and not detail.satisfied):
            first[detail.profile_id] = detail
    return first


def compute_media_pending(
    media: MediaRead,
    all_profiles: list[TrailerProfileRead],
    attempts: dict[tuple[int, str], DownloadAttemptRead] | None = None,
) -> MediaPendingView:
    """Build the per-profile matrix for one media item.

    Every profile gets a row (the matrix shows non-matching and disabled
    profiles too); engine truth (satisfied/pending) comes from the same
    evaluate_satisfaction call the download task makes. `attempts` is
    keyed by (profile id, unit).

    A per-season profile has one row, which shows its first unsatisfied
    season, and lists each season in `seasons`.
    """
    if attempts is None:
        attempts = {
            (a.profile_id, a.unit): a
            for a in attempt_manager.read_for_media(media.id)
        }
    enabled_profiles = [p for p in all_profiles if p.enabled]

    # `matches` is display info for ALL profiles; the engine run below only
    # considers enabled ones (identical to the download task).
    matching_ids = {p.id for p in find_matching_profiles(media, all_profiles)}
    matching_enabled = find_matching_profiles(media, enabled_profiles)
    videos = None
    if needs_videos(matching_enabled):
        videos = video_manager.read_candidates(
            media.id, video_type=None, any_season=True
        )
    result = evaluate_satisfaction(media, matching_enabled, videos)
    details_by_id = _first_details(result.details)
    unsatisfied_ids = {p.id for p in result.unsatisfied}

    # Downloads owned outside the engine run (disabled/non-matching
    # profiles) still show as satisfied-by-own-download in the matrix.
    own_download_ids: dict[int, int] = {}
    for download in media.downloads:
        if download.file_exists and download.profile_id:
            own_download_ids.setdefault(download.profile_id, download.id)

    rows: list[MediaPendingProfile] = []
    for profile in sorted(all_profiles, key=lambda p: p.priority):
        detail = details_by_id.get(profile.id)
        upgrade = False
        upgrade_state = None
        unit = unit_key(None)
        if detail is not None:
            unit = unit_key(detail.season)
            satisfied = detail.satisfied
            satisfied_by = detail.satisfied_by
            satisfied_via = detail.via
            upgrade = detail.upgrade
            upgrade_state = detail.upgrade_state
        else:
            satisfied_by = own_download_ids.get(profile.id)
            satisfied = satisfied_by is not None
            satisfied_via = "own_download" if satisfied else None
        pending = profile.id in unsatisfied_ids
        attempt = attempts.get((profile.id, unit))  # type: ignore[arg-type]
        backing_off = (
            pending and attempt is not None and not is_eligible(attempt)
        )
        rows.append(
            MediaPendingProfile(
                profile_id=profile.id,
                profile_name=_profile_name(profile),
                enabled=profile.enabled,
                matches=profile.id in matching_ids,
                satisfied=satisfied,
                satisfied_by=satisfied_by,
                satisfied_via=satisfied_via,
                pending=pending,
                upgrade=upgrade,
                upgrade_state=upgrade_state,
                backing_off=backing_off,
                attempt_count=attempt.attempt_count if attempt else 0,
                last_error=attempt.last_error if attempt else None,
                next_eligible_at=(
                    next_eligible_at(attempt) if attempt else None
                ),
                seasons=_season_rows(profile.id, result, attempts),
            )
        )
    return MediaPendingView(
        media_id=media.id,
        monitor=media.monitor,
        has_tmdb_id=bool(media.tmdb_id),
        tmdb_asked=media.last_videos_refresh is not None,
        profiles=rows,
    )


def _season_rows(
    profile_id: int,
    result: SatisfactionResult,
    attempts: dict[tuple[int, str], DownloadAttemptRead],
) -> list[MediaPendingSeason]:
    """The season rows of one profile, from the same satisfaction run."""
    rows: list[MediaPendingSeason] = []
    for detail in result.details:
        if detail.profile_id != profile_id or detail.season is None:
            continue
        attempt = attempts.get((profile_id, unit_key(detail.season)))
        pending = not detail.satisfied
        rows.append(
            MediaPendingSeason(
                season=detail.season,
                satisfied=detail.satisfied,
                satisfied_by=detail.satisfied_by,
                satisfied_via=detail.via,
                pending=pending,
                upgrade=detail.upgrade,
                upgrade_state=detail.upgrade_state,
                backing_off=(
                    pending and attempt is not None and not is_eligible(attempt)
                ),
                attempt_count=attempt.attempt_count if attempt else 0,
                last_error=attempt.last_error if attempt else None,
                next_eligible_at=(
                    next_eligible_at(attempt) if attempt else None
                ),
            )
        )
    return rows


def compute_library_pending(
    limit: int = 100, offset: int = 0
) -> PendingSummary:
    """Library-wide pending view — exactly the download task's work list
    (monitored media, enabled profiles, satisfaction, backoff), computed
    without writes. Powers preview mode and the summary endpoint (W8)."""
    offset = max(0, offset)
    limit = max(1, min(limit, 1000))
    all_profiles = trailerprofile.get_trailerprofiles()
    enabled_profiles = [p for p in all_profiles if p.enabled]

    items: list[PendingSummaryItem] = []
    pending_media_ids: set[int] = set()
    pending_pairs = 0
    backoff_pairs = 0

    for work in scan_library(enabled_profiles):
        # A unit that waits for TMDB is not work: the download task skips
        # it without an attempt, so it is not counted either.
        if not work.to_act:
            continue
        media = work.media
        pending_media_ids.add(media.id)
        details = {(d.profile_id, d.season): d for d in work.result.details}
        eligible_keys = {unit.key for unit in work.eligible}
        for unit in work.to_act:
            profile = unit.profile
            detail = details[unit.key]
            attempt = work.attempt(unit)
            eligible = unit.key in eligible_keys
            if eligible:
                pending_pairs += 1
            else:
                backoff_pairs += 1
            items.append(
                PendingSummaryItem(
                    media_id=media.id,
                    title=media.title,
                    is_movie=media.is_movie,
                    profile_id=profile.id,
                    profile_name=_profile_name(profile),
                    season=unit.season,
                    reason="pending" if eligible else "backoff",
                    upgrade=detail.upgrade,
                    upgrade_state=detail.upgrade_state,
                    next_eligible_at=(
                        next_eligible_at(attempt) if attempt else None
                    ),
                )
            )

    return PendingSummary(
        total_media=len(pending_media_ids),
        pending_pairs=pending_pairs,
        backoff_pairs=backoff_pairs,
        items=items[offset : offset + limit],
        limit=limit,
        offset=offset,
    )


def media_awaiting_tmdb() -> list[int]:
    """The media items that wait for TMDB to list a video.

    A profile with `Upgrade To TMDB` keeps its trailer while TMDB
    lists nothing for it, and that includes a media item that Trailarr
    never asked TMDB about. A profile with `Search YouTube` off has
    nothing to download while no known video of its type suits it (W3).
    Neither is in the pending list, so the refresh task asks TMDB about
    these, so that the upgrade or the download can happen at all.

    Returns:
        list[int]: The media ids, in library order.
    """
    enabled_profiles = [
        p for p in trailerprofile.get_trailerprofiles() if p.enabled
    ]
    if not needs_videos(enabled_profiles):
        return []
    return [
        work.media.id
        for work in scan_library(enabled_profiles)
        if any(d.awaiting_tmdb for d in work.result.details)
    ]


# A (media, profile) pair reaches the library banner after this many failed
# runs. One failure can be a bad day at YouTube. Two runs are at least a day
# apart, so a second failure says the cause did not go away on its own.
FAILING_MIN_ATTEMPTS = 2


class FailingDownload(BaseModel):
    """One (media, profile, season) unit whose downloads keep failing."""

    media_id: int
    title: str
    is_movie: bool
    profile_id: int
    profile_name: str
    # The season of the unit, for a per-season profile (Phase 10).
    season: int | None = None
    attempt_count: int
    # The reason of the last failure, with the fix when Trailarr knows it.
    last_error: str | None
    next_eligible_at: datetime
    # The trailer is on disk, and the failing download replaces it.
    upgrade: bool = False


def compute_failing_downloads() -> list[FailingDownload]:
    """The downloads that failed on `FAILING_MIN_ATTEMPTS` runs or more.

    The library page shows these in a banner, with a quick filter, so a
    user finds the items to fix without reading the log. Only a pair that
    the download task would still act on counts: an item that was fixed by
    hand, an unmonitored item, or a profile that no longer matches drops
    off. Reads the attempt rows, which exist only while a download keeps
    failing, so this costs one query plus one read per failing item.

    Returns:
        list[FailingDownload]: One row per pair, by title.
    """
    attempts = [
        attempt
        for attempt in attempt_manager.read_all()
        if attempt.attempt_count >= FAILING_MIN_ATTEMPTS
    ]
    if not attempts:
        return []
    enabled_profiles = [
        p for p in trailerprofile.get_trailerprofiles() if p.enabled
    ]
    by_media: dict[int, list[DownloadAttemptRead]] = {}
    for attempt in attempts:
        by_media.setdefault(attempt.media_id, []).append(attempt)

    failing: list[FailingDownload] = []
    for media_id, media_attempts in by_media.items():
        try:
            media = media_manager.read(media_id)
        except ItemNotFoundError:
            # The item is gone. Its attempt rows go with it.
            continue
        if not media.monitor:
            continue
        matching = find_matching_profiles(media, enabled_profiles)
        if not matching:
            continue
        videos = None
        if needs_videos(matching):
            videos = video_manager.read_candidates(
                media.id, video_type=None, any_season=True
            )
        # Backoff does not matter here: a failing unit is backing off.
        work = evaluate_media_work(media, matching, videos, {})
        units = {(u.profile.id, u.unit): u for u in work.to_act}
        upgrades = {
            (d.profile_id, unit_key(d.season))
            for d in work.result.details
            if d.upgrade
        }
        for attempt in media_attempts:
            unit = units.get((attempt.profile_id, attempt.unit))
            if unit is None:
                continue
            profile = unit.profile
            failing.append(
                FailingDownload(
                    media_id=media.id,
                    title=media.title,
                    is_movie=media.is_movie,
                    profile_id=attempt.profile_id,
                    profile_name=_profile_name(profile),
                    season=unit.season,
                    attempt_count=attempt.attempt_count,
                    last_error=attempt.last_error,
                    next_eligible_at=next_eligible_at(attempt),
                    upgrade=(attempt.profile_id, attempt.unit) in upgrades,
                )
            )
    failing.sort(
        key=lambda f: (f.title.lower(), f.profile_name.lower(), f.season or 0)
    )
    return failing


class UnmonitoredUpgrades(BaseModel):
    """The media items that `Upgrade To TMDB Trailer` skips because they
    are not monitored."""

    media_ids: list[int]
    # How many of these items also get a new download for another profile
    # when they are monitored. The banner says so before the user agrees.
    other_downloads: int = 0


def compute_unmonitored_upgrades() -> UnmonitoredUpgrades:
    """The unmonitored items with a trailer that the TMDB upgrade would
    check if they were monitored.

    Before v0.10.0, Trailarr turned monitoring off when it downloaded a
    trailer. Phase 4 kept those values, so in a library from that time
    most items with a trailer are not monitored. The download task and
    the Refresh Video Lists task skip an unmonitored item, so the upgrade
    never reaches it. The library page shows these items in a banner, and
    the user decides whether to monitor them (#707). Trailarr does not
    change `monitor` itself: it belongs to the user.

    An item counts when an upgrade profile that matches it replaces its
    trailer, or keeps it because Trailarr never asked TMDB about the item.
    An item whose trailer is a TMDB trailer already does not count, and
    neither does one that TMDB lists nothing for, or one with no TMDB id.

    Returns:
        UnmonitoredUpgrades: The media ids, in library order.
    """
    enabled_profiles = [
        p for p in trailerprofile.get_trailerprofiles() if p.enabled
    ]
    if not any(upgrade_enabled(p) for p in enabled_profiles):
        return UnmonitoredUpgrades(media_ids=[])
    # Check each item as it is after the user monitors it. A profile can
    # filter on `monitor`, so the current value gives the wrong profiles.
    unmonitored = (
        media.model_copy(update={"monitor": True})
        for media in media_manager.read_all_generator(downloaded_only=True)
        if not media.monitor
    )
    media_ids: list[int] = []
    other_downloads = 0
    for media, result in _evaluate_media(unmonitored, enabled_profiles):
        # Refresh Video Lists skips an item with no TMDB id, so monitoring
        # it never gets an answer from TMDB.
        never_asked = bool(media.tmdb_id) and media.last_videos_refresh is None
        if not any(
            d.upgrade or (d.satisfied and d.awaiting_tmdb and never_asked)
            for d in result.details
        ):
            continue
        media_ids.append(media.id)
        # A profile that waits for TMDB is skipped by the download task,
        # so only a plain pending profile is a new download.
        if any(
            not d.satisfied and not d.upgrade and not d.awaiting_tmdb
            for d in result.details
        ):
            other_downloads += 1
    return UnmonitoredUpgrades(
        media_ids=media_ids, other_downloads=other_downloads
    )


@dataclass(frozen=True)
class MediaWork:
    """What the download task would do for one media item.

    The library preview, the scan of the download task, and the check
    before each download all read this, so they cannot disagree (hygiene
    H21). Before, each had its own copy of the rule, and the scan kept
    the units that wait for TMDB while the other two dropped them.
    """

    media: MediaRead
    result: SatisfactionResult
    # The unsatisfied units that do not wait for TMDB: the work.
    to_act: list[ProfileUnit]
    # The units of `to_act` that are not backing off after failures.
    eligible: list[ProfileUnit]
    # The unsatisfied units that wait for TMDB to list a video. Not work:
    # the refresh task asks TMDB about them (`media_awaiting_tmdb`).
    waiting: list[ProfileUnit]
    # The attempt rows of the item, by (profile id, unit).
    attempts: dict[tuple[int, str], DownloadAttemptRead]

    def attempt(self, unit: ProfileUnit) -> DownloadAttemptRead | None:
        """The attempt row of a unit, if a download of it failed."""
        return self.attempts.get((unit.profile.id, unit.unit))  # type: ignore[arg-type]


def eligible_units(
    units: list[ProfileUnit],
    attempts: dict[tuple[int, str], DownloadAttemptRead],
) -> list[ProfileUnit]:
    """The units that are not backing off. Each unit (a season, or the
    whole item) backs off on its own."""
    return [
        unit
        for unit in units
        if is_eligible(attempts.get((unit.profile.id, unit.unit)))  # type: ignore[arg-type]
    ]


def evaluate_media_work(
    media: MediaRead,
    matching: list[TrailerProfileRead],
    videos: list[MediaVideoRead] | None,
    attempts: dict[tuple[int, str], DownloadAttemptRead],
) -> MediaWork:
    """Run the satisfaction rule for one media item and split its units.

    Args:
        media (MediaRead): The media item.
        matching (list[TrailerProfileRead]): The enabled profiles that
            match it.
        videos (list[MediaVideoRead] | None): Its known videos, or None
            when no profile needs them.
        attempts (dict): Its attempt rows, by (profile id, unit).

    Returns:
        MediaWork: The units to act on, the eligible ones, and the ones
            that wait for TMDB.
    """
    result = evaluate_satisfaction(media, matching, videos)
    awaiting = {
        (d.profile_id, d.season) for d in result.details if d.awaiting_tmdb
    }
    to_act = [unit for unit in result.units if unit.key not in awaiting]
    waiting = [unit for unit in result.units if unit.key in awaiting]
    return MediaWork(
        media=media,
        result=result,
        to_act=to_act,
        eligible=eligible_units(to_act, attempts),
        waiting=waiting,
        attempts=attempts,
    )


def scan_library(
    enabled_profiles: list[TrailerProfileRead],
    stop_event: threading.Event | None = None,
) -> Iterator[MediaWork]:
    """Evaluate every monitored media item that an enabled profile matches.

    Reads the attempt rows and the known videos once for the library, not
    once for each item. Writes nothing: the download task applies the
    claims of each result itself.

    Args:
        enabled_profiles (list[TrailerProfileRead]): The enabled profiles.
        stop_event (threading.Event | None): Ends the scan early when set.

    Yields:
        MediaWork: One for each media item that a profile matches.
    """
    if not enabled_profiles:
        return
    attempts_by_media: dict[int, dict[tuple[int, str], DownloadAttemptRead]] = {}
    for attempt in attempt_manager.read_all():
        attempts_by_media.setdefault(attempt.media_id, {})[
            (attempt.profile_id, attempt.unit)
        ] = attempt
    videos_needed = needs_videos(enabled_profiles)
    videos_by_media = read_known_videos(enabled_profiles)
    tags_by_media = read_tags_if_needed(enabled_profiles)
    rows = media_manager.read_all_generator(monitored_only=True)
    try:
        for media in rows:
            if stop_event is not None and stop_event.is_set():
                return
            matching = find_matching_profiles(
                media, enabled_profiles, tags_by_media=tags_by_media
            )
            if not matching:
                continue
            # An item with no rows gets an empty list, not None: an empty
            # list is an answer ("TMDB lists nothing"), and None would
            # leave the item undecided.
            videos = (
                videos_by_media.get(media.id, []) if videos_needed else None
            )
            yield evaluate_media_work(
                media, matching, videos, attempts_by_media.get(media.id, {})
            )
    finally:
        # The generator holds a database session until it is closed.
        close = getattr(rows, "close", None)
        if close is not None:
            close()


def _evaluate_media(
    media_items: Iterable[MediaRead],
    enabled_profiles: list[TrailerProfileRead],
) -> Iterator[tuple[MediaRead, SatisfactionResult]]:
    """Run the satisfaction rule over the given media items.

    A media item that no enabled profile matches is left out.

    When the profiles need the known videos, an item with no rows gets an
    empty list, not None: an empty list is an answer ("TMDB lists
    nothing"), and None would leave the item undecided.
    """
    videos_needed = needs_videos(enabled_profiles)
    videos_by_media = read_known_videos(enabled_profiles)
    tags_by_media = read_tags_if_needed(enabled_profiles)
    for media in media_items:
        matching = find_matching_profiles(
            media, enabled_profiles, tags_by_media=tags_by_media
        )
        if not matching:
            continue
        videos = videos_by_media.get(media.id, []) if videos_needed else None
        yield media, evaluate_satisfaction(media, matching, videos)
