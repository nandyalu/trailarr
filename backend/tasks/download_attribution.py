"""Give a trailer profile to a download that has none.

A download recorded before profiles existed, or found on disk by the
scanner, has no profile. This pass matches each one against the profiles
whose filters the media satisfies, and reports the ones it cannot place.
"""

from collections import defaultdict

from app_logger import ModuleLogger
import database.manager.download as download_manager
import database.manager.media as media_manager
import database.manager.trailerprofile as trailerprofile_manager
from database.models.download import DownloadRead
from services.profiles import can_claim, find_matching_profiles, unit_taken

logger = ModuleLogger("DownloadAttribution")


async def attribute_unattributed_downloads() -> None:
    """Attribute active downloads recorded without a profile (profile_id=0)
    to the user's trailer profiles.

    For each media item with unattributed downloads, profiles matching the
    media are considered in priority order (ignoring filter conditions on
    download-state fields — see STATE_FILTER_FIELDS). Each
    unattributed download (oldest first) is assigned the next matching
    profile that doesn't already own an active download for that media.
    Downloads with no matching profile left to claim them stay at
    profile_id=0 and can be picked up by a later run (e.g. after the user
    adds a profile that matches).
    """
    unattributed = download_manager.read_unattributed()
    if not unattributed:
        logger.info("Every trailer download has a profile.")
        return

    profiles = trailerprofile_manager.get_trailerprofiles()
    if not profiles:
        logger.warning(
            f"{len(unattributed)} trailer downloads have no profile, and"
            " there are no trailer profiles to give them."
        )
        return

    downloads_by_media: dict[int, list[DownloadRead]] = defaultdict(list)
    for download in unattributed:
        downloads_by_media[download.media_id].append(download)

    claimed_count = 0
    unclaimed_count = 0
    for media_id, downloads in downloads_by_media.items():
        try:
            media = media_manager.read(media_id)
        except Exception as e:
            logger.warning(
                f"Trailarr could not give a profile to the downloads of"
                f" this media item: {e}",
                **logger.media(media_id),
            )
            unclaimed_count += len(downloads)
            continue

        # (profile id, season) of each active download: a per-season
        # profile has one unit for each season (Phase 10, wargame W6).
        used_units = {
            (d.profile_id, d.season_number)
            for d in media.downloads
            if d.file_exists and d.profile_id
        }
        matching_profiles = find_matching_profiles(
            media, profiles, ignore_state_filters=True
        )
        # Downloads are ordered oldest first; assign matching profiles in
        # priority order so the oldest download gets the highest priority.
        # A profile takes a file of its own video type only (Phase 9,
        # wargame W4): a teaser file never goes to a trailer profile.
        for download in downloads:
            profile = next(
                (
                    p
                    for p in matching_profiles
                    if can_claim(p, download.video_type, download.season_number)
                    and not unit_taken(p, download.season_number, used_units)
                ),
                None,
            )
            if profile is None:
                unclaimed_count += 1
                # The causes need different fixes, so name them apart:
                # no matching profile → adjust profile filters; all matching
                # profiles taken → extra/duplicate trailer file for media;
                # no profile of the type → add one, or leave the file.
                same_type = [
                    p
                    for p in matching_profiles
                    if p.video_type == download.video_type
                ]
                if (
                    download.season_number is not None
                    and same_type
                    and not any(p.per_season for p in same_type)
                ):
                    reason = (
                        f"it is a video for season {download.season_number},"
                        " and no profile takes season videos"
                    )
                elif same_type:
                    reason = (
                        "all matching profiles already have a download"
                        " (extra trailer file?)"
                    )
                elif matching_profiles:
                    reason = (
                        "no matching profile downloads a"
                        f" {download.video_type.replace('_', ' ')}"
                    )
                else:
                    reason = "no profile filters match this media"
                logger.info(
                    f"Download '{download.file_name}' of '{media.title}'"
                    f" has no profile: {reason}. You can set a profile on"
                    " the Media Details page.",
                    **logger.media(media_id),
                )
                continue
            used_units.add((profile.id, download.season_number))
            download_manager.update_profile_id(download.id, profile.id)
            claimed_count += 1
            logger.info(
                f"Trailarr gave the download '{download.file_name}' of"
                f" '{media.title}' to the trailer profile"
                f" '{profile.customfilter.filter_name}'.",
                **logger.media(media_id),
            )

    logger.info(
        f"Trailarr gave a profile to {claimed_count} downloads."
        f" {unclaimed_count} downloads still have none. The lines above say"
        " why for each one."
    )


def count_tracked_media() -> tuple[int, int]:
    """Count media that have at least one active download record.

    Returns (tracked_count, media_count). Phase 5 removed the stored
    mirror flags, so download rows are the only measure of
    downloaded-ness — this is telemetry, not a gate.
    """
    tracked_count = 0
    media_count = 0
    for media in media_manager.read_all_generator():
        media_count += 1
        if any(d.file_exists for d in media.downloads):
            tracked_count += 1
    return tracked_count, media_count


async def run_attribution_pass() -> None:
    """Run the download attribution pass.

    Phase 3 removed the mirror-flag fixup step that used to chain
    here; Phase 5 removed the mirror columns themselves, and with them the
    mirror-vs-downloads health report — download rows are the only record
    of downloaded-ness now.
    """
    await attribute_unattributed_downloads()
