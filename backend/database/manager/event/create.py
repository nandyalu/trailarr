"""Add an event in the history to the database."""

from typing import Callable

from sqlmodel import Session, desc, select, or_

from database.models.event import (
    Event,
    EventCreate,
    EventRead,
    EventSource,
    EventType,
)
from database.engine import read_session, write_session

EventListener = Callable[[EventRead | EventCreate], None]

# Functions to call after an event is stored. The database layer must not
# import from services/, so services register themselves here at startup
# instead. See services/notifications/dispatcher.py and main.py.
_listeners: list[EventListener] = []


def subscribe(listener: EventListener) -> None:
    """Ask to be called each time an event is stored.

    Registering the same function twice has no effect.

    Args:
        listener (EventListener): The function to call with the new event.
    """
    if listener not in _listeners:
        _listeners.append(listener)


def _notify(event: EventRead | EventCreate) -> None:
    """Give the new event to every listener. Fire-and-forget: a listener
    that raises must not stop the event from being stored."""
    for listener in _listeners:
        try:
            listener(event)
        except Exception:
            pass


@write_session
def create(
    event_create: EventCreate,
    *,
    _session: Session = None,  # type: ignore
) -> EventRead:
    """Create a new event in the database. \n
    Args:
        event_create (EventCreate): The event data to create.
        _session (Session, Optional): A session to use for the database connection.
            Default is None, in which case a new session will be created. \n
    Returns:
        EventRead: The created event data.
    """
    db_event = Event.model_validate(event_create)
    _session.add(db_event)
    _session.commit()
    _session.refresh(db_event)
    event_read = EventRead.model_validate(db_event)
    _notify(event_read)
    return event_read


@write_session
def create_if_not_exists(
    event_create: EventCreate,
    *,
    _session: Session = None,  # type: ignore
) -> tuple[EventRead, bool]:
    """Create a new event in the database only if one doesn't already exist \
        for the same media_id and event_type. \n
    Useful for skip events where we only want to record once per media item. \n
    Args:
        event_create (EventCreate): The event data to create.
        _session (Session, Optional): A session to use for the database connection.
            Default is None, in which case a new session will be created. \n
    Returns:
        tuple[EventRead, bool]: Tuple of the event and a boolean indicating \
            if it was newly created (True) or already existed (False).
    """
    statement = select(Event).where(
        Event.media_id == event_create.media_id,
        Event.event_type == event_create.event_type,
    )
    db_event = _session.exec(statement).first()
    if db_event:
        return EventRead.model_validate(db_event), False

    db_event = Event.model_validate(event_create)
    _session.add(db_event)
    _session.commit()
    _session.refresh(db_event)
    event_read = EventRead.model_validate(db_event)
    _notify(event_read)
    return event_read, True


@write_session
def create_bulk(
    events: list[EventCreate],
    *,
    _session: Session = None,  # type: ignore
) -> None:
    """Insert a list of events in a single write session / transaction.
    Args:
        events (list[EventCreate]): The events to create.
        _session (Session, Optional): A session to use for the database connection.
            Default is None, in which case a new session will be created.
    """
    for event_create in events:
        db_event = Event.model_validate(event_create)
        _session.add(db_event)
    _session.commit()
    for event_create in events:
        _notify(event_create)


@read_session
def _has_skip_event(
    media_id: int,
    skip_reason: str,
    *,
    _session: Session = None,  # type: ignore
) -> bool:
    """Check if the last skip or download event of a media item is a skip
    for the same reason."""
    statement = (
        select(Event.event_type, Event.new_value)
        .where(Event.media_id == media_id)
        .where(
            or_(
                Event.event_type == EventType.DOWNLOAD_SKIPPED,
                Event.event_type == EventType.TRAILER_DOWNLOADED,
            )
        )
        .order_by(desc(Event.created_at))
    )
    existing = _session.exec(statement).first()
    return existing is not None and tuple(existing) == (
        EventType.DOWNLOAD_SKIPPED,
        skip_reason,
    )


def create_skip_event_if_not_exists(
    media_id: int,
    skip_reason: str,
    source_detail: str = "",
    *,
    _session: Session = None,  # type: ignore
) -> tuple[EventRead | None, bool]:
    """Track when a trailer download is skipped for a media item. \n
    This event is only recorded if there isn't already a recent skip event (same reason) \
        or has a download event after it for the media item to avoid spamming events. \n
    Subsequent calls for the same media_id will be ignored. \n
    Args:
        media_id (int): The media ID to create the skip event for.
        skip_reason (str): The reason the download was skipped.
        source_detail (str, Optional): The source detail (e.g., task name).
        _session (Session, Optional): A session to use for the database connection.
            Default is None, in which case a new session will be created. \n
    Returns:
        tuple[EventRead | None, bool]: Tuple of the event (None if already exists) \
            and a boolean indicating if it was created.
    """
    # Most calls find the event and write nothing. Check first without the
    # write lock, so that a skip does not wait for a library refresh.
    if _has_skip_event(media_id, skip_reason, _session=_session):
        return None, False
    return _create_skip_event(
        media_id, skip_reason, source_detail, _session=_session
    )


@write_session
def _create_skip_event(
    media_id: int,
    skip_reason: str,
    source_detail: str,
    *,
    _session: Session = None,  # type: ignore
) -> tuple[EventRead | None, bool]:
    """Create the skip event. Checks again, because another task can add
    the same event before this one gets the write lock."""
    if _has_skip_event(media_id, skip_reason, _session=_session):
        return None, False

    event_create = EventCreate(
        media_id=media_id,
        event_type=EventType.DOWNLOAD_SKIPPED,
        source=EventSource.SYSTEM,
        source_detail=source_detail,
        new_value=skip_reason,
    )
    db_event = Event.model_validate(event_create)
    _session.add(db_event)
    _session.commit()
    _session.refresh(db_event)
    event_read = EventRead.model_validate(db_event)
    _notify(event_read)
    return event_read, True
