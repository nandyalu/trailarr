"""Shared helpers for reading and writing a trailer profile."""

from typing import Sequence

from sqlmodel import Session, update

from database.models.media import Media
from database.models.trailerprofile import (
    TrailerProfile,
    TrailerProfileRead,
)


def convert_to_read_item(
    db_profile: TrailerProfile,
) -> TrailerProfileRead:
    """
    Convert a TrailerProfile database object to a TrailerProfileRead object.
    Args:
        db_profile (TrailerProfile): TrailerProfile database object
    Returns:
        TrailerProfileRead: TrailerProfileRead object
    """
    trailerprofile_read = TrailerProfileRead.model_validate(db_profile)
    return trailerprofile_read


def convert_to_read_list(
    db_profile_list: Sequence[TrailerProfile],
) -> list[TrailerProfileRead]:
    """
    Convert a list of TrailerProfile database objects to a list of \
        TrailerProfileRead objects.
    Args:
        db_profile_list (list[TrailerProfile]): List of TrailerProfile\
            database objects
    Returns:
        list[TrailerProfileRead]: List of TrailerProfileRead objects
    """
    if not db_profile_list or len(db_profile_list) == 0:
        return []
    trailerprofile_read_list: list[TrailerProfileRead] = []
    for db_profile in db_profile_list:
        trailerprofile_read = TrailerProfileRead.model_validate(db_profile)
        trailerprofile_read_list.append(trailerprofile_read)
    return trailerprofile_read_list


def forget_series_tmdb_refresh(
    db_profile: TrailerProfile,
    *,
    was_active: bool,
    _session: Session,
) -> None:
    """Make the next run ask TMDB about every series again.

    A per-season profile needs the TMDB list of each season. A series
    asked about in the last 7 days has only the list of the show, so a
    profile that starts to want seasons would wait up to 7 days. The
    change runs in the transaction of the profile.

    Args:
        db_profile (TrailerProfile): The profile after the change.
        was_active (bool): True when the profile was an enabled
            per-season profile before the change.
        _session (Session): The session of the profile change.
    """
    if was_active or not (db_profile.enabled and db_profile.per_season):
        return
    _session.exec(  # type: ignore[call-overload]
        update(Media)
        .where(Media.is_movie == False)  # noqa: E712
        .values(last_videos_refresh=None)
    )
