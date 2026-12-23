"""Change a trailer download that is already stored."""

import os

from sqlmodel import Session

from . import base
from database.models.download import (
    Download,
    DownloadCreate,
    DownloadRead,
)
from database.engine import write_session


@write_session
def update(
    download_id: int,
    download_create: DownloadCreate,
    *,
    _session: Session = None,  # type: ignore
) -> DownloadRead:
    """
    Update a download in the database.
    Args:
        download_id (int): The ID of the download to update.
        download_create (DownloadCreate): The new data for the download.
        _session (Session, optional): A session to use for the database connection. Defaults to None.
    Returns:
        DownloadRead: The updated download.
    Raises:
        ItemNotFoundError: If the download with the given ID is not found.
        ValueError: If the download is invalid.
    """
    # Get the existing download from the database
    download_db = base._get_db_item(download_id, _session)

    # Update the fields of the existing download
    _update_data = download_create.model_dump(exclude_unset=True)
    download_db.sqlmodel_update(_update_data)

    # Validate the updated download
    Download.model_validate(download_db)

    # Commit the changes to the database
    # _session.add(download_db)
    _session.commit()
    _session.refresh(download_db)
    return base.convert_to_read_item(download_db)


@write_session
def mark_as_deleted(
    download_id: int,
    *,
    _session: Session = None,  # type: ignore
) -> None:
    """
    Mark a download as deleted in the database.
    Args:
        download_id (int): The ID of the download to mark as deleted.
        _session (Session, optional): A session to use for the database connection. Defaults to None.
    Raises:
        ItemNotFoundError: If the download with the given ID is not found.
    """
    # Get the existing download from the database
    download_db = base._get_db_item(download_id, _session)

    # Mark the download as deleted
    download_db.file_exists = False

    # Commit the changes to the database
    _session.add(download_db)
    _session.commit()


@write_session
def mark_as_restored(
    download_id: int,
    new_path: str | None = None,
    *,
    _session: Session = None,  # type: ignore
) -> bool:
    """
    Mark a deleted download as on disk again.
    The disk scan can record the same file while the Cleanup Task examines
    it. So this checks again, under the write lock, that no active download
    has the path. Two active downloads for one file are a duplicate.
    Args:
        download_id (int): The ID of the download to restore.
        new_path (str | None): The path of the file when it is not the
            stored path: the file was renamed or moved. None keeps the path.
        _session (Session, optional): A session to use for the database connection. Defaults to None.
    Returns:
        bool: True when the download was restored. False when it is active
            already, or when an active download has its path.
    Raises:
        ItemNotFoundError: If the download with the given ID is not found.
    """
    download_db = base._get_db_item(download_id, _session)
    if download_db.file_exists:
        return False
    path = new_path or download_db.path
    if base._has_active_download_at(path, _session):
        return False
    download_db.file_exists = True
    download_db.path = path
    download_db.file_name = os.path.basename(path)
    _session.add(download_db)
    _session.commit()
    return True


@write_session
def update_profile_id(
    download_id: int,
    profile_id: int,
    *,
    video_type: str | None = None,
    _session: Session = None,  # type: ignore
) -> None:
    """
    Set the owning trailer profile for a download.
    Used to attribute downloads recorded without a profile (profile_id=0)
    to the profile that should own them.
    Args:
        download_id (int): The ID of the download to update.
        profile_id (int): The ID of the TrailerProfile to attribute it to.
        video_type (str | None): The type the download takes with the
            profile. A person who assigns a file to a profile says what
            the file is, so the row records the type of the profile.
            None keeps the type of the row.
        _session (Session, optional): A session to use for the database connection. Defaults to None.
    Raises:
        ItemNotFoundError: If the download with the given ID is not found.
    """
    download_db = base._get_db_item(download_id, _session)
    download_db.profile_id = profile_id
    # A file that a profile owns is not ignored.
    download_db.ignored = False
    if video_type is not None:
        download_db.video_type = video_type
    _session.add(download_db)
    _session.commit()


@write_session
def set_ignored(
    download_id: int,
    ignored: bool,
    *,
    _session: Session = None,  # type: ignore
) -> None:
    """
    Ignore a download that has no profile, or stop ignoring it.
    The person says that the file is not a trailer or extra for Trailarr,
    for example a special in an `Extras` folder. The row stays, so the
    next files scan does not add the file again.
    Args:
        download_id (int): The ID of the download to update.
        ignored (bool): True to ignore the download, False to stop.
        _session (Session, optional): A session to use for the database connection. Defaults to None.
    Raises:
        ItemNotFoundError: If the download with the given ID is not found.
        ValueError: If a profile owns the download. Only a download with
            no profile can be ignored.
    """
    download_db = base._get_db_item(download_id, _session)
    if ignored and download_db.profile_id != 0:
        raise ValueError(
            f"A profile owns the download {download_id}. Only a download"
            " with no profile can be ignored."
        )
    download_db.ignored = ignored
    _session.add(download_db)
    _session.commit()
