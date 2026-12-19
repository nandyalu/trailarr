"""Add a media item to the database."""

from datetime import datetime, timezone
from sqlmodel import Session, col, or_, select

from . import base
import database.manager.connection as connection_manager
from database.models.media import (
    Media,
    MediaCreate,
    MediaRead,
)
from database.engine import write_session
from exceptions import ItemNotFoundError


@write_session
def create(
    media_create: MediaCreate,
    *,
    _session: Session = None,  # type: ignore
) -> MediaRead:
    """Create a single new media item in the database.\n
    Args:
        media_create (MediaCreate): The media item to create.
        _session (Session, Optional): A session to use for the database connection.\n
    Returns:
        MediaRead: The created MediaRead object.
    Raises:
        ItemNotFoundError: If the connection_id is invalid.
    """
    if not connection_manager.exists(
        media_create.connection_id, _session=_session
    ):
        raise ItemNotFoundError("Connection", media_create.connection_id)
    db_media = Media.model_validate(media_create)
    _session.add(db_media)
    _session.commit()
    _session.refresh(db_media)
    return MediaRead.model_validate(db_media)


@write_session
def create_or_update_bulk(
    media_create_list: list[MediaCreate],
    *,
    _session: Session = None,  # type: ignore
) -> list[tuple[MediaRead, bool, bool, bool]]:
    """Create or update multiple media objects in the database at once. \n
    If media already exists, it will be updated, otherwise it will be created.\n
    Args:
        media_create_list (list[MediaCreate]): List of media objects to create or update.\n
        _session (Session, Optional): A session to use for the database connection.\n
            Default is None, in which case a new session will be created.\n
    Returns:
        list[tuple[MediaRead, bool, bool, bool]]: List of tuples with MediaRead object, \
            created, updated, and arr_linked flags. `downloads` is always empty.\n
        Example::\n
            [(<MediaRead obj 1>, True, False), (<MediaRead obj 2>, False, False), ...] \n
    Raises:
        ItemNotFoundError: If any of the connections with provided connection_id's are invalid.
        ValidationError: If any of the media items are invalid.
    """
    _check_connection_exists_bulk(media_create_list, session=_session)
    db_media_list: list[tuple[Media, bool, bool, bool]] = []
    new_count: int = 0
    updated_count: int = 0
    for media_create in media_create_list:
        db_media, created, updated, arr_linked = _create_or_update(
            media_create, _session
        )
        db_media_list.append((db_media, created, updated, arr_linked))
        if created:
            new_count += 1
        if updated:
            updated_count += 1
    _session.flush()
    results = [
        (_read_without_downloads(db_media), created, updated, arr_linked)
        for db_media, created, updated, arr_linked in db_media_list
    ]
    _session.commit()
    return results


@write_session
def plex_create_or_update_bulk(
    items: list[MediaCreate],
    *,
    _session: Session = None,  # type: ignore
) -> list[tuple[MediaRead, bool, bool, bool]]:
    """Create or update media rows for a Plex sync chunk.

    Matches each item to an existing DB row in three stages:
    1. Exact match on folder_path.
    2. Prefix match — a stored path that is a parent of the item's path.
       A stored path at or above a library root never matches.
    3. txdb id fallback — (txdb_id, is_movie) when exactly one eligible
       row matches. Eligible: Arr rows not linked to a different Plex
       connection, and Plex-only rows of the same connection.
    One query loads the rows that can match an item of the chunk.

    Args:
        items: Parsed Plex media items with arr_id=0, plex_* fields set, and
               folder_path already path-mapped.
        _session: Session; created automatically if not provided.

    Returns:
        list of (MediaRead, created, newly_linked, plex_fields_changed) per item.
          `downloads` is always empty in MediaRead.
        - created: True for new rows.
        - newly_linked: True when plex_connection_id changed on an existing row.
        - plex_fields_changed: True when any plex field was written to the DB.
    """
    if not items:
        return []

    _check_connection_exists_bulk(items, session=_session)

    # Load only the rows that can match: the folder of an item, a parent of
    # it, or the same txdb id. A stored path can end with a separator.
    paths: set[str] = set()
    for item in items:
        if item.folder_path:
            paths.add(item.folder_path)
            for parent in _parent_folders(item.folder_path):
                paths.update((parent, f"{parent}/", f"{parent}\\"))
    txdb_ids = {item.txdb_id for item in items if item.txdb_id}
    id_path_stmt = select(
        Media.id,
        Media.folder_path,
        Media.txdb_id,
        Media.is_movie,
        Media.arr_id,
        Media.connection_id,
        Media.plex_connection_id,
    ).where(col(Media.folder_path).is_not(None))
    id_path_stmt = id_path_stmt.where(
        or_(
            col(Media.folder_path).in_(paths),
            col(Media.txdb_id).in_(txdb_ids),
        )
    ).order_by(col(Media.id))
    all_id_paths = _session.exec(id_path_stmt).all()
    exact_map: dict[str, int] = {
        path: mid for mid, path, *_rest in all_id_paths if path and mid
    }
    # The same rows, with no separator at the end of the path. The first row
    # wins when two rows have the same folder.
    parent_map: dict[str, int] = {}
    for mid, path, *_rest in all_id_paths:
        if path and mid:
            parent_map.setdefault(path.rstrip("/\\"), mid)
    # (txdb_id, is_movie) → (id, arr_id, connection_id, plex_connection_id)
    # rows, for the stage-3 id fallback
    txdb_map: dict[tuple[str, bool], list[tuple[int, int, int, int | None]]]
    txdb_map = {}
    for mid, _path, txdb, movie, arr_id, conn_id, plex_conn_id in all_id_paths:
        if mid and txdb:
            txdb_map.setdefault((txdb, movie), []).append(
                (mid, arr_id, conn_id, plex_conn_id)
            )
    library_roots = base._library_root_paths(_session)

    db_results: list[tuple[Media, bool, bool, bool]] = []

    for media_create in items:
        folder_path = media_create.folder_path or ""

        # Stage 1: exact match
        existing_id: int | None = (
            exact_map.get(folder_path) if folder_path else None
        )

        # Stage 2: prefix match — stored path is a parent directory
        if existing_id is None and folder_path:
            best_norm = next(
                (p for p in _parent_folders(folder_path) if p in parent_map),
                "",
            )
            best_id = parent_map.get(best_norm) if best_norm else None
            # Never link to a row whose folder is a library root (bad data
            # from old versions) — it would match every item in the library.
            if best_id is not None and base._is_at_or_above_library_root(
                best_norm, library_roots
            ):
                best_id = None
            existing_id = best_id

        # Stage 3: txdb id fallback — link by (txdb_id, is_movie) when the
        # folder did not match. Eligible rows:
        # - Arr rows not already linked to a different Plex connection
        #   (never steal a row from another Plex server), and
        # - Plex-only rows of this same connection (folder move/rename).
        # The link is made only when exactly one row is eligible. More
        # than one match (e.g. the same movie in two Radarr instances)
        # stays unlinked: linking to an arbitrary row would be wrong.
        matched_by_txdb = False
        if existing_id is None and media_create.txdb_id:
            eligible = [
                mid
                for mid, arr_id, conn_id, plex_conn_id in txdb_map.get(
                    (media_create.txdb_id, media_create.is_movie), []
                )
                if (
                    arr_id
                    and plex_conn_id in (None, media_create.plex_connection_id)
                )
                or (not arr_id and conn_id == media_create.connection_id)
            ]
            if len(eligible) == 1:
                existing_id = eligible[0]
                matched_by_txdb = True

        if existing_id is not None:
            db_media = base._get_db_item(existing_id, _session)
            newly_linked = (
                db_media.plex_connection_id != media_create.plex_connection_id
            )
            # Only sync media_filename for Plex-only rows (arr_id == 0)
            plex_media_filename = (
                media_create.media_filename
                if not db_media.arr_id and media_create.media_filename
                else None
            )
            # Season count is synced for Plex-only series rows too — for
            # Arr-linked rows Sonarr stays authoritative. A value of 0 is
            # never written over an existing count: it can also mean the
            # leaves listing produced no season data this refresh.
            plex_season_count = (
                media_create.season_count
                if not db_media.arr_id
                and not media_create.is_movie
                and media_create.season_count > 0
                else None
            )
            # A txdb-id match means the Plex folder moved or was renamed.
            # Follow the move for Plex-only rows; Arr rows keep the Arr
            # folder (the Arr application stays authoritative).
            plex_folder_update = (
                folder_path
                if matched_by_txdb
                and not db_media.arr_id
                and folder_path
                and db_media.folder_path != folder_path
                else None
            )
            changed = (
                db_media.plex_rating_key != media_create.plex_rating_key
                or db_media.plex_section_key != media_create.plex_section_key
                or db_media.plex_connection_id
                != media_create.plex_connection_id
                or (
                    plex_media_filename is not None
                    and db_media.media_filename != plex_media_filename
                )
                or (
                    plex_season_count is not None
                    and db_media.season_count != plex_season_count
                )
                or plex_folder_update is not None
            )
            if changed:
                db_media.plex_rating_key = media_create.plex_rating_key
                db_media.plex_section_key = media_create.plex_section_key
                db_media.plex_connection_id = media_create.plex_connection_id
                if plex_media_filename is not None:
                    db_media.media_filename = plex_media_filename
                if plex_season_count is not None:
                    _ask_tmdb_about_new_seasons(
                        db_media,
                        plex_season_count,
                        old_count=db_media.season_count,
                    )
                    db_media.season_count = plex_season_count
                if plex_folder_update is not None:
                    db_media.folder_path = plex_folder_update
                db_media.updated_at = datetime.now(timezone.utc)
                _session.add(db_media)
            db_results.append((db_media, False, newly_linked, changed))
        else:
            db_media = Media.model_validate(media_create)
            _session.add(db_media)
            db_results.append((db_media, True, False, False))

    _session.flush()
    results = [
        (_read_without_downloads(db_media), created, newly_linked, changed)
        for db_media, created, newly_linked, changed in db_results
    ]
    _session.commit()
    return results


def _read_without_downloads(db_media: Media) -> MediaRead:
    """Read a row that a sync wrote, without its downloads.

    A sync does not use the downloads, and to load them takes one query for
    each item. Call this after a flush and before the commit. The commit
    expires each row, and then each row needs one more query.
    """
    return MediaRead.model_validate(db_media.model_dump())


def _parent_folders(folder_path: str) -> list[str]:
    """Return the parents of a folder, from the nearest to the farthest.

    Both `/` and `\\` are separators. The path itself is not in the list.
    """
    return [
        folder_path[:i]
        for i in range(len(folder_path) - 1, 0, -1)
        if folder_path[i] in "/\\" and folder_path[i - 1] not in "/\\"
    ]


def _check_connection_exists_bulk(
    media_items: list[MediaCreate], session: Session
) -> None:
    """🚨This is a private method🚨 \n
    Check if a connection exists in the database for multiple media items.\n
    Args:
        media_items (list[MediaCreate]): List of media items to check.
        session (Session): A session to use for the database connection.\n
    Raises:
        ItemNotFoundError: If any of the connections with provided connection_id's are invalid.
    """
    connection_ids = {media.connection_id for media in media_items}
    for connection_id in connection_ids:
        if not connection_manager.exists(connection_id, _session=session):
            raise ItemNotFoundError("Connection", connection_id)
    return


def _create_or_update(
    media_create: MediaCreate, session: Session
) -> tuple[Media, bool, bool, bool]:
    """🚨This is a private method🚨 \n
    Create or update a media in the database. \n
    If media already exists, it will be updated, otherwise it will be created.\n
    Does not commit the changes to database. Only adds to session.\n
    Args:
        media_create (MediaCreate): The media to create or update.
        _session (Session): A session to use for the database connection.\n
    Returns:
        tuple[Media, bool, bool, bool]: Media object and flags for created, updated,
            and arr_linked (True when a Plex-only row was adopted by this Arr item).\n
        Example::\n
            (<Media obj>, True, False, False)
    """
    db_media = _read_if_exists(
        media_create.connection_id, media_create.txdb_id, session
    )
    arr_linked = False
    if db_media is None:
        # Fallback: adopt a Plex-only row at the same folder path to avoid duplicates.
        plex_row = _read_plex_only_by_folder_path(
            media_create.folder_path, session
        )
        if plex_row is not None:
            db_media = plex_row
            arr_linked = True
    if db_media:
        # Exists (or newly adopted Plex-only row), update it.
        # exclude_none=True preserves plex_* fields when adopting a Plex-only row.
        media_update_data = media_create.model_dump(
            exclude_unset=True,
            # exclude_defaults=True,
            exclude_none=True,
            exclude={
                "arr_video_id",
                "downloaded_at",
                "created_at",
                "updated_at",
                # Phase 4: monitor is user intent — the creation default set
                # by the sync managers must never overwrite an existing row.
                "monitor",
            },
        )
        old_season_count = db_media.season_count
        db_media.sqlmodel_update(media_update_data)
        _ask_tmdb_about_new_seasons(
            db_media, db_media.season_count, old_count=old_season_count
        )
        _updated = False
        if base.has_updated(
            db_media,
            media_create,
            ignore_attrs={
                "monitor",
                "updated_at",
                "downloaded_at",
                "arr_video_id",
                "created_at",
            },
        ):
            db_media.updated_at = datetime.now(timezone.utc)
            _updated = True
        session.add(db_media)
        return db_media, False, _updated, arr_linked
    else:
        # Doesn't exist, Create it
        db_media = Media.model_validate(media_create)
        session.add(db_media)
        return db_media, True, False, False


def _ask_tmdb_about_new_seasons(
    db_media: Media, new_count: int, *, old_count: int | None
) -> None:
    """Forget the last TMDB refresh of a series that got a new season.

    The TMDB answer stays fresh for 7 days. A new season has no TMDB list
    yet, so a per-season profile would wait up to 7 days for it. The next
    download task asks TMDB again.
    """
    if not db_media.is_movie and new_count > (old_count or 0):
        db_media.last_videos_refresh = None


def _read_plex_only_by_folder_path(
    folder_path: str | None,
    session: Session,
) -> Media | None:
    """🚨This is a private method🚨 \n
    Find a Plex-only media item (arr_id=0) by folder path within an existing session.

    Two-stage lookup matching read_by_folder_path semantics:
    1. Exact match on folder_path.
    2. Prefix match: stored path is a parent directory of the given path.
    Returns None if folder_path is falsy or no Plex-only item matches.
    """
    if not folder_path:
        return None
    # Stage 1: exact match
    statement = (
        select(Media)
        .where(Media.folder_path == folder_path)
        .where(Media.arr_id == 0)
    )
    db_media = session.exec(statement).first()
    if db_media:
        return db_media
    # Stage 2: prefix match (stored path is a parent of folder_path)
    id_path_stmt = (
        select(Media.id, Media.folder_path)
        .where(col(Media.folder_path).is_not(None))
        .where(Media.arr_id == 0)
    )
    rows = session.exec(id_path_stmt).all()
    best_id: int | None = None
    best_norm: str = ""
    for row_id, row_path in rows:
        if not row_path or not row_id:
            continue
        norm = row_path.rstrip("/\\")
        if (
            folder_path.startswith(norm + "/")
            or folder_path.startswith(norm + "\\")
        ) and len(norm) > len(best_norm):
            best_id = row_id
            best_norm = norm
    if best_id is None:
        return None
    # Never adopt a row whose folder is a library root (bad data from old
    # versions). Such a row is a parent of every series/movie folder in
    # that library — the first new Arr item would adopt it together with
    # all files and trailers wrongly attributed to it.
    if base._is_at_or_above_library_root(
        best_norm, base._library_root_paths(session)
    ):
        return None
    return base._get_db_item(best_id, session)


def _read_if_exists(
    connection_id: int,
    txdb_id: str,
    session: Session,
) -> Media | None:
    """🚨This is a private method🚨 \n
    Check if a media item exists in the database for any given connection and arr ids.\n
    Args:
        connection_id (int): The id of the connection to check.
        txdb_id (str): The txdb id of the media item to check.
        session (Session): A session to use for the database connection.\n
    Returns:
        Media | None: The media object if it exists, otherwise None.
    """
    statement = (
        select(Media)
        .where(Media.connection_id == connection_id)
        .where(Media.txdb_id == txdb_id)
    )
    db_media = session.exec(statement).first()
    return db_media
