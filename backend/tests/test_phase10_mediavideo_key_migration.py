"""The key of a known video takes the season (Phase 10, refresh note R2).

Upgrades the v0.14.5 release fixture, checks the new key, then downgrades
and upgrades again. The downgrade keeps one row for each video: the row of
the show.
"""

import os
import sqlite3
import subprocess
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).parent / "fixtures" / "dbs" / "v0_14_5_profiles.sql"

INSERT = (
    "INSERT INTO mediavideo (media_id, video_id, source, season, video_type,"
    " sequence, name, official, added_at, updated_at)"
    " VALUES (?, ?, 'TMDB', ?, 'trailer', 0, '', 1,"
    " '2026-12-06 00:00:00', '2026-12-06 00:00:00')"
)


def _alembic(env: dict, *args: str) -> None:
    result = subprocess.run(
        ["uv", "run", "alembic", *args],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 0, result.stderr[-2000:]


@pytest.fixture(scope="module")
def database(tmp_path_factory):
    data_dir = tmp_path_factory.mktemp("phase10_key") / "appdata"
    (data_dir / "logs").mkdir(parents=True)
    db_path = data_dir / "trailarr.db"
    db = sqlite3.connect(db_path)
    db.executescript(FIXTURE.read_text())
    db.commit()
    db.close()
    env = {
        **os.environ,
        "APP_DATA_DIR": str(data_dir),
        "PYTHONPATH": str(BACKEND_DIR),
        "LOG_LEVEL": "Error",
    }
    _alembic(env, "upgrade", "head")
    return db_path, env


def test_the_key_includes_the_season(database):
    db_path, _ = database
    db = sqlite3.connect(db_path)
    db.execute(INSERT, (4, "showvideo01", None))
    db.execute(INSERT, (4, "showvideo01", 1))
    db.execute(INSERT, (4, "showvideo01", 2))
    with pytest.raises(sqlite3.IntegrityError):
        # Two NULL seasons are one key, not two.
        db.execute(INSERT, (4, "showvideo01", None))
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(INSERT, (4, "showvideo01", 1))
    db.commit()
    db.close()


def test_the_downgrade_keeps_the_show_row(database):
    db_path, env = database
    _alembic(env, "downgrade", "c0ed75f97373")
    db = sqlite3.connect(db_path)
    rows = db.execute(
        "SELECT season FROM mediavideo"
        " WHERE media_id = 4 AND video_id = 'showvideo01'"
    ).fetchall()
    assert rows == [(None,)]
    assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    db.close()
    _alembic(env, "upgrade", "head")
    db = sqlite3.connect(db_path)
    names = {
        r[0]
        for r in db.execute(
            "SELECT name FROM sqlite_master WHERE tbl_name = 'mediavideo'"
        )
    }
    db.close()
    assert "uq_mediavideo_media_season_video" in names
