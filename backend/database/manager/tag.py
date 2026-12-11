"""Tags and the media items that have them (#491).

Tags are user-owned state. Only an API request from the user calls the
write functions here; no task does.
"""

from sqlalchemy import func, text
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from database.engine import read_session, write_session
from database.models.tag import (
    MediaTag,
    Tag,
    TagCreate,
    TagRead,
    tag_name_key,
)
from exceptions import ItemExistsError, ItemNotFoundError


def _to_read(tag: Tag, media_count: int = 0) -> TagRead:
    return TagRead(
        id=tag.id,  # type: ignore[arg-type]
        name=tag.name,
        media_count=media_count,
        added_at=tag.added_at,
    )


def _get(tag_id: int, _session: Session) -> Tag:
    tag = _session.get(Tag, tag_id)
    if tag is None:
        raise ItemNotFoundError("Tag", tag_id)
    return tag


def _media_count(tag_id: int, _session: Session) -> int:
    statement = select(func.count()).where(MediaTag.tag_id == tag_id)
    return int(_session.exec(statement).one())


def _taken_name(
    name: str, exclude_id: int | None, _session: Session
) -> str | None:
    """The name of another tag that has this name in any case, or None.
    'reviewed' finds 'Reviewed', and the error names the tag the user has."""
    statement = select(Tag.name).where(Tag.name_key == tag_name_key(name))
    if exclude_id is not None:
        statement = statement.where(Tag.id != exclude_id)
    return _session.exec(statement).first()


def _exists_error(name: str) -> ItemExistsError:
    return ItemExistsError(f"The tag '{name}' exists already.")


@read_session
def read_all(
    *,
    _session: Session = None,  # type: ignore
) -> list[TagRead]:
    """Get every tag with the number of media items that have it, by name."""
    counts = (
        select(MediaTag.tag_id, func.count().label("media_count"))
        .group_by(col(MediaTag.tag_id))
        .subquery()
    )
    statement = (
        select(Tag, func.coalesce(counts.c.media_count, 0))
        .outerjoin(counts, col(Tag.id) == counts.c.tag_id)
        .order_by(col(Tag.name_key))
    )
    return [_to_read(tag, count) for tag, count in _session.exec(statement)]


@read_session
def read(
    tag_id: int,
    *,
    _session: Session = None,  # type: ignore
) -> TagRead:
    """Get one tag.

    Raises:
        ItemNotFoundError: If no tag has this id.
    """
    tag = _get(tag_id, _session)
    return _to_read(tag, _media_count(tag_id, _session))


@read_session
def read_ids_by_media(
    *,
    _session: Session = None,  # type: ignore
) -> dict[int, set[int]]:
    """Get the tag ids of every media item, in one query. A library-wide
    pass reads these once, not once for each item and profile (#787
    review). An item with no tags is not in the result."""
    result: dict[int, set[int]] = {}
    statement = select(MediaTag.media_id, MediaTag.tag_id)
    for media_id, tag_id in _session.exec(statement).all():
        result.setdefault(media_id, set()).add(tag_id)
    return result


@read_session
def read_ids_for_media(
    media_id: int,
    *,
    _session: Session = None,  # type: ignore
) -> set[int]:
    """Get the ids of the tags that a media item has. A profile filter on
    tags reads these (Tags Stage 2)."""
    statement = select(MediaTag.tag_id).where(MediaTag.media_id == media_id)
    return set(_session.exec(statement).all())


@write_session
def create(
    tag: TagCreate,
    *,
    _session: Session = None,  # type: ignore
) -> TagRead:
    """Create a tag.

    Raises:
        ItemExistsError: If a tag has this name, in any case.
    """
    if taken := _taken_name(tag.name, None, _session):
        raise _exists_error(taken)
    db_tag = Tag(name=tag.name, name_key=tag_name_key(tag.name))
    _session.add(db_tag)
    try:
        _session.commit()
    except IntegrityError:
        # Another request created the same name in the meantime.
        _session.rollback()
        raise _exists_error(tag.name)
    _session.refresh(db_tag)
    return _to_read(db_tag)


@write_session
def rename(
    tag_id: int,
    tag: TagCreate,
    *,
    _session: Session = None,  # type: ignore
) -> TagRead:
    """Give a tag a new name. Its media items keep it, and a view filter
    that uses it keeps working, because a filter stores the tag id.

    Raises:
        ItemNotFoundError: If no tag has this id.
        ItemExistsError: If another tag has the new name, in any case.
    """
    db_tag = _get(tag_id, _session)
    if taken := _taken_name(tag.name, tag_id, _session):
        raise _exists_error(taken)
    db_tag.name = tag.name
    db_tag.name_key = tag_name_key(tag.name)
    _session.add(db_tag)
    try:
        _session.commit()
    except IntegrityError:
        _session.rollback()
        raise _exists_error(tag.name)
    _session.refresh(db_tag)
    return _to_read(db_tag, _media_count(tag_id, _session))


@write_session
def delete_tag(
    tag_id: int,
    *,
    _session: Session = None,  # type: ignore
) -> TagRead:
    """Delete a tag. Its `media_tag` rows go with it (cascade). A view
    filter that uses the tag then matches nothing (wargame W1).

    Returns:
        TagRead: The deleted tag, with the number of media items it was on.

    Raises:
        ItemNotFoundError: If no tag has this id.
    """
    db_tag = _get(tag_id, _session)
    deleted = _to_read(db_tag, _media_count(tag_id, _session))
    _session.delete(db_tag)
    _session.commit()
    return deleted


@write_session
def add_to_media(
    tag_id: int,
    media_ids: list[int],
    *,
    _session: Session = None,  # type: ignore
) -> int:
    """Put a tag on media items, in one statement (wargame W2).

    A media item that has the tag already is left as it is, and an id that
    is not a media item is left out.

    Returns:
        int: How many media items got the tag.

    Raises:
        ItemNotFoundError: If no tag has this id.
    """
    _get(tag_id, _session)
    if not media_ids:
        return 0
    result = _session.execute(
        text(
            "INSERT OR IGNORE INTO media_tag (media_id, tag_id)"
            " SELECT id, :tag_id FROM media WHERE id IN"
            " (SELECT value FROM json_each(:media_ids))"
        ),
        {"tag_id": tag_id, "media_ids": _json_ids(media_ids)},
    )
    _session.commit()
    return int(result.rowcount or 0)  # type: ignore[attr-defined]


@write_session
def remove_from_media(
    tag_id: int,
    media_ids: list[int],
    *,
    _session: Session = None,  # type: ignore
) -> int:
    """Take a tag off media items, in one statement (wargame W2).

    Returns:
        int: How many media items lost the tag.

    Raises:
        ItemNotFoundError: If no tag has this id.
    """
    _get(tag_id, _session)
    if not media_ids:
        return 0
    result = _session.execute(
        text(
            "DELETE FROM media_tag WHERE tag_id = :tag_id AND media_id IN"
            " (SELECT value FROM json_each(:media_ids))"
        ),
        {"tag_id": tag_id, "media_ids": _json_ids(media_ids)},
    )
    _session.commit()
    return int(result.rowcount or 0)  # type: ignore[attr-defined]


def _json_ids(media_ids: list[int]) -> str:
    """The ids as a JSON array, for `json_each`. One bound parameter holds
    every id, so a selection of thousands of items stays one statement and
    does not reach the SQLite limit on bound parameters."""
    return "[" + ",".join(str(int(media_id)) for media_id in media_ids) + "]"
