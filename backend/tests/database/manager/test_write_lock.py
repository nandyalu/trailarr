"""Work that must not wait for, or must not extend, the database write lock."""

import asyncio
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from unittest.mock import patch

import pytest
from sqlalchemy import event

import database.manager.event as event_manager
import database.manager.media as media_manager
from api.v1 import tasks as tasks_api
from database.engine import db_write_lock, engine, get_session
from database.models.connection import ArrType, Connection
from database.models.media import MediaCreate
from database.models.task_config import ScheduledTaskConfigUpdate


@pytest.fixture
def plex_id() -> int:
    with get_session() as session:
        connection = Connection(
            name="LockTest",
            arr_type=ArrType.PLEX,
            url="http://localhost:32400",
            api_key="LOCKTEST_KEY",
        )
        session.add(connection)
        session.commit()
        assert connection.id is not None
        return connection.id


def _item(plex_id: int, txdb_id: str, folder_path: str) -> MediaCreate:
    return MediaCreate(
        connection_id=plex_id,
        arr_id=0,
        is_movie=True,
        title=txdb_id,
        txdb_id=txdb_id,
        folder_path=folder_path,
        plex_connection_id=plex_id,
        plex_rating_key=txdb_id,
        plex_section_key="1",
    )


@contextmanager
def _lock_held_by_another_thread() -> Iterator[None]:
    held, release = threading.Event(), threading.Event()

    def hold() -> None:
        with db_write_lock:
            held.set()
            release.wait(10)

    thread = threading.Thread(target=hold)
    thread.start()
    held.wait(5)
    try:
        yield
    finally:
        release.set()
        thread.join()


def test_a_known_skip_does_not_wait_for_the_write_lock(plex_id: int) -> None:
    media_id = media_manager.plex_create_or_update_bulk(
        [_item(plex_id, "lock-skip", "/lock/skip")]
    )[0][0].id
    event_manager.create_skip_event_if_not_exists(media_id, "reason")
    results: list[bool] = []

    def skip_again() -> None:
        results.append(
            event_manager.create_skip_event_if_not_exists(media_id, "reason")[
                1
            ]
        )

    with _lock_held_by_another_thread():
        thread = threading.Thread(target=skip_again)
        thread.start()
        thread.join(3)
        assert results == [False]


def test_a_sync_does_not_query_the_downloads(plex_id: int) -> None:
    items = [_item(plex_id, f"lock-dl-{i}", f"/lock/dl/{i}") for i in range(3)]
    media_manager.plex_create_or_update_bulk(items)
    statements: list[str] = []

    def record(_conn, _cursor, statement, *_args) -> None:
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    try:
        media_manager.plex_create_or_update_bulk(items)
        media_manager.create_or_update_bulk(items)
    finally:
        event.remove(engine, "before_cursor_execute", record)
    assert statements
    assert not [s for s in statements if "FROM download" in s]


@pytest.mark.parametrize("end", ["", "/", "\\"])
def test_the_nearest_parent_folder_matches(plex_id: int, end: str) -> None:
    base = f"/lock/parent{ord(end) if end else 0}"
    _far, near = media_manager.plex_create_or_update_bulk(
        [
            _item(plex_id, f"far{base}", base),
            _item(plex_id, f"near{base}", f"{base}/show{end}"),
        ]
    )
    result = media_manager.plex_create_or_update_bulk(
        [_item(plex_id, f"child{base}", f"{base}/show/Season 1/extra")]
    )
    assert result[0][0].id == near[0].id


@pytest.mark.asyncio
async def test_a_task_config_update_does_not_block_the_event_loop() -> None:
    """`reschedule_task` can wait minutes for the write lock."""
    release = threading.Event()

    def wait_for_lock(**_kwargs) -> str:
        assert release.wait(5), "the event loop did not run"
        return "updated"

    update = ScheduledTaskConfigUpdate(
        task_name="Task", interval_seconds=3600, delay_seconds=60
    )
    key = next(iter(tasks_api.schedules.TASK_REGISTRY))
    with patch.object(tasks_api.schedules, "reschedule_task", wait_for_lock):
        request = asyncio.create_task(
            tasks_api.update_task_config(key, "id", update)
        )
        await asyncio.sleep(0.05)
        release.set()
        assert await request == "updated"
