"""Decide whether a profile already has the trailer it wants.

A profile is satisfied when a download for it exists and its file is still
on disk. An existing download with no profile can be claimed by a profile
that matches, so Trailarr does not download the same trailer again.

A profile with `Upgrade To TMDB` on asks one more thing: is one of
its downloads a video that the upgrade accepts? When TMDB lists a trailer
for it and none of its downloads is one, it is not satisfied, and the
download task replaces the trailer (plans/track-tmdb-upgrade.md).
"""

from dataclasses import dataclass, field
from typing import Literal

from database.models.download import is_unknown_video
from database.models.media import MediaRead
from database.models.mediavideo import MediaVideoRead
from database.models.trailerprofile import TrailerProfileRead
from services.profiles import can_claim
from services.trailers.resolver import (
    choose_candidates,
    upgrade_enabled,
    upgrade_keeps,
    upgrade_targets,
)

# Why `Upgrade To TMDB` acts on a profile, or why it does not. The
# pending view shows these, so a user sees why a trailer is replaced, or
# why it stays, without reading the log.
UpgradeState = Literal[
    # The trailer is a known video that TMDB does not list.
    "replace_not_tmdb",
    # Nothing shows which video the trailer is, and the profile replaces
    # such trailers.
    "replace_unknown",
    # The trailer is a TMDB trailer, or a video the user chose.
    "matched",
    # TMDB lists nothing the profile can use, or was not asked yet.
    "awaiting_tmdb",
    # Nothing shows which video the trailer is, and `Replace Unknown
    # Videos` is off, so it stays.
    "unknown_kept",
]


@dataclass
class ProfileSatisfaction:
    """Per-profile explanation of the satisfaction decision (Phase 3).

    Built inside the SAME loop as the decision itself, so the pending
    endpoint / details matrix can never disagree with the download task.
    `via` is one of "own_download", "claim" when satisfied; None when the
    profile is unsatisfied (pending).

    `upgrade` is True when the profile is unsatisfied only because its
    trailer is not a TMDB trailer and TMDB lists one. `awaiting_tmdb` is
    True when an upgrade profile keeps its trailer because TMDB lists
    nothing for it yet — the refresh task asks TMDB again about these.
    `upgrade_state` says which of these applies, and why, for the pending
    view; it is None when the upgrade is off or inert.
    """

    profile_id: int
    satisfied: bool
    satisfied_by: int | None = None  # download id
    via: str | None = None
    upgrade: bool = False
    awaiting_tmdb: bool = False
    upgrade_state: UpgradeState | None = None


@dataclass
class SatisfactionResult:
    """Outcome of evaluating which matching profiles still need a download.

    - `unsatisfied`: matching profiles with no active download of their own
      (priority order) — the profiles the download task should act on.
    - `claims`: (download_id, profile_id) pairs where an unattributed active
      download should be attributed to a matching profile instead of
      downloading again. The caller persists these.
    - `details`: one ProfileSatisfaction per matching profile (Phase 3) —
      the explanation feed for the pending endpoint.
    """

    unsatisfied: list[TrailerProfileRead] = field(default_factory=list)
    claims: list[tuple[int, int]] = field(default_factory=list)
    details: list[ProfileSatisfaction] = field(default_factory=list)


def evaluate_satisfaction(
    media: MediaRead,
    matching_profiles: list[TrailerProfileRead],
    videos: list[MediaVideoRead] | None = None,
) -> SatisfactionResult:
    """THE Phase-2 rule: a profile is satisfied iff an active
    (file_exists=True) download exists with its profile_id, or an
    unattributed active download of its video type can be claimed for it.
    Downloads — not any stored flag — decide what still needs downloading.

    Phase 4 removed the legacy stop-monitoring carve-out: satisfaction is
    purely per-profile ownership now. Users with multiple profiles matching
    the same media get one download per profile — exactly what overlapping
    profiles configure.

    A profile with `Upgrade To TMDB` on is satisfied only when one
    of its downloads is a video that the upgrade accepts, or when there is
    no such video to upgrade to. `videos` holds the USER and TMDB rows of
    the media item; without them no upgrade can be decided, and the profile
    keeps its trailer.

    Pure function: no I/O, no writes. `media.downloads` must be loaded.
    """
    active = [d for d in media.downloads if d.file_exists]

    # Phase 9: a profile owns its downloads by id, whatever their type: a
    # download takes the type of its profile, and changes with it. A
    # claim is different: an unattributed file can only satisfy a profile
    # of its own type. A featurette on disk never counts as the trailer.
    used_profile_ids = {d.profile_id for d in active if d.profile_id}
    own_download_ids = {}
    for download in active:
        if download.profile_id and download.profile_id not in own_download_ids:
            own_download_ids[download.profile_id] = download.id
    unattributed = sorted(
        (d for d in active if d.profile_id == 0),
        key=lambda d: d.added_at,
    )

    result = SatisfactionResult()
    for profile in sorted(matching_profiles, key=lambda p: p.priority):
        if profile.id in used_profile_ids:
            # satisfied by its own download
            owned = [d for d in active if d.profile_id == profile.id]
            detail = ProfileSatisfaction(
                profile_id=profile.id,
                satisfied=True,
                satisfied_by=own_download_ids.get(profile.id),
                via="own_download",
            )
            _check_upgrade(detail, profile, owned, videos)
            _add(result, profile, detail)
            continue
        claimable = next(
            (
                d
                for d in unattributed
                if can_claim(profile, d.video_type, d.season_number)
            ),
            None,
        )
        if claimable is not None:
            # satisfied by claiming an existing file. The claim stands
            # even when the file is then upgraded: it is the file of
            # this profile either way.
            claimed = claimable
            unattributed.remove(claimed)
            result.claims.append((claimed.id, profile.id))
            used_profile_ids.add(profile.id)
            detail = ProfileSatisfaction(
                profile_id=profile.id,
                satisfied=True,
                satisfied_by=claimed.id,
                via="claim",
            )
            _check_upgrade(detail, profile, [claimed], videos)
            _add(result, profile, detail)
            continue
        detail = ProfileSatisfaction(profile_id=profile.id, satisfied=False)
        _check_waits_for_tmdb(detail, profile, videos)
        result.unsatisfied.append(profile)
        result.details.append(detail)
    return result


def needs_videos(profiles: list[TrailerProfileRead]) -> bool:
    """Whether `evaluate_satisfaction` needs the known videos for these
    profiles: an upgrade reads them, and so does a profile that cannot
    search, to know whether it waits for TMDB."""
    return any(
        p.upgrade_to_tmdb or not getattr(p, "search_youtube", True)
        for p in profiles
    )


def _check_waits_for_tmdb(
    detail: ProfileSatisfaction,
    profile: TrailerProfileRead,
    videos: list[MediaVideoRead] | None,
) -> None:
    """Mark a pending profile that has nothing to download yet (W3).

    A profile with `Search YouTube` off takes known videos only. When no
    known video of its type suits it, there is nothing to try: the
    download task skips it without a failed attempt, the refresh task
    asks TMDB about the item again, and the matrix says that the profile
    waits for TMDB. Without the videos nothing can be decided, and the
    profile stays plain pending.
    """
    if getattr(profile, "search_youtube", True) or videos is None:
        return
    candidates = [c for c in videos if c.video_type == profile.video_type]
    if choose_candidates(candidates, profile):
        return
    detail.awaiting_tmdb = True
    detail.upgrade_state = "awaiting_tmdb"


def _check_upgrade(
    detail: ProfileSatisfaction,
    profile: TrailerProfileRead,
    owned: list,
    videos: list[MediaVideoRead] | None,
) -> None:
    """Apply `Upgrade To TMDB` to a satisfied profile, in place.

    A download whose video the upgrade accepts keeps the profile
    satisfied, and so does a video the user chose, in any language. With
    no video to upgrade to, the trailer stays, and the refresh task asks
    TMDB about it again.

    A download with no known video id is not a match: nothing shows that
    it is a TMDB trailer. Most such files came from the id that Radarr
    reports, which is a TMDB trailer, so a profile replaces them only when
    `Replace Unknown Videos` is on. Otherwise they stay, and the pending
    view says so.

    An upgrade that is off, or on but inert without a TMDB key or with
    `Always Search` on, is not waiting for TMDB. Marking it so made the
    refresh task ask TMDB about the whole library every seven days for
    nothing (Copilot review on #696).
    """
    if not upgrade_enabled(profile):
        return
    targets = upgrade_targets(videos or [], profile)
    if not targets:
        detail.awaiting_tmdb = True
        detail.upgrade_state = "awaiting_tmdb"
        return
    kept = upgrade_keeps(videos or [], targets)
    if any(d.youtube_id in kept for d in owned):
        detail.upgrade_state = "matched"
        return
    known = [d for d in owned if not is_unknown_video(d.youtube_id)]
    if not known and not profile.replace_unknown_videos:
        detail.upgrade_state = "unknown_kept"
        return
    detail.satisfied = False
    detail.satisfied_by = None
    detail.via = None
    detail.upgrade = True
    detail.upgrade_state = "replace_not_tmdb" if known else "replace_unknown"


def _add(
    result: SatisfactionResult,
    profile: TrailerProfileRead,
    detail: ProfileSatisfaction,
) -> None:
    """Record a detail, and the profile as unsatisfied when it is."""
    result.details.append(detail)
    if not detail.satisfied:
        result.unsatisfied.append(profile)
