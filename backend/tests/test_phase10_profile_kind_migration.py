"""Phase 10: every profile gets a kind (movies or series) at the upgrade.

The fixture `v0_14_5_profiles.sql` holds the profiles a v0.14.5 library
can have:

- 1 `Movie Trailers` and 2 `Series Trailers`: the defaults, with one
  `is_movie` condition each (wargame W1);
- 3 `Movie Featurettes`: the v0.13.1 extras profile, `is_movie` true;
- 4 `Everything`: no condition and a name with no kind (wargame W2);
- 5 `TV Extras`: no condition, the name says series;
- 6 `Sonarr Downloads` (disabled): a condition on the Sonarr connection;
- 7 `Broken Kind`: `is_movie` true AND false, so it matched nothing.

A series with 3 seasons has its show trailer, owned by profile 2, and a
season-2 trailer in `Season 02/Trailers/` with no owner (refresh note R4).

After the upgrade and the startup passes, every profile has its kind, no
profile filter holds `is_movie`, a view filter still does, the two
profiles that no rule decides are disabled and marked for review, the
season file has its season, and nothing new is pending.
"""

import json
import os
import sqlite3
import subprocess
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).parent / "fixtures" / "dbs" / "v0_14_5_profiles.sql"

CHECK_SCRIPT = """
import asyncio, json
from tasks.startup_passes import run_startup_passes
from services.trailers.trailers.pending import compute_library_pending

asyncio.run(run_startup_passes())
summary = compute_library_pending(limit=1000, offset=0)
print("PENDING:" + json.dumps(
    sorted([i.media_id, i.profile_id, i.reason] for i in summary.items)
))
"""


def _run(cmd: list[str], env: dict, timeout: int) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd, cwd=BACKEND_DIR, env=env, capture_output=True, text=True, timeout=timeout
    )


@pytest.fixture(scope="module")
def upgraded(tmp_path_factory):
    data_dir = tmp_path_factory.mktemp("phase10") / "appdata"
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
        "LOG_LEVEL": "Info",
    }
    result = _run(["uv", "run", "alembic", "upgrade", "head"], env, 180)
    assert result.returncode == 0, result.stderr[-2000:]
    log = result.stdout + result.stderr
    passes = _run(["uv", "run", "python", "-c", CHECK_SCRIPT], env, 300)
    assert passes.returncode == 0, passes.stderr[-2000:]
    lines = [l for l in passes.stdout.splitlines() if l.startswith("PENDING:")]
    assert lines, passes.stdout[-2000:]
    pending = json.loads(lines[-1][len("PENDING:"):])
    return db_path, log, pending


def _profiles(db_path) -> dict[int, tuple]:
    db = sqlite3.connect(db_path)
    rows = db.execute(
        "SELECT id, for_movies, enabled, needs_review FROM trailerprofile"
    ).fetchall()
    db.close()
    return {r[0]: r[1:] for r in rows}


def test_every_profile_gets_its_kind(upgraded):
    db_path, _, _ = upgraded
    # (for_movies, enabled, needs_review)
    assert _profiles(db_path) == {
        1: (1, 1, 0),  # is_movie true
        2: (0, 1, 0),  # is_movie false
        3: (1, 1, 0),  # is_movie true (v0.13.1 featurette profile)
        4: (1, 0, 1),  # W2: nothing says the kind
        5: (0, 1, 0),  # the name says TV
        6: (0, 0, 0),  # the Sonarr connection; it stays disabled
        7: (1, 0, 1),  # contradicting conditions
    }


def test_the_default_profiles_stay_enabled(upgraded):
    """W1: a default database has no profile to review."""
    db_path, _, _ = upgraded
    profiles = _profiles(db_path)
    assert profiles[1][1:] == (1, 0)
    assert profiles[2][1:] == (1, 0)


def test_is_movie_leaves_profile_filters_only(upgraded):
    db_path, _, _ = upgraded
    db = sqlite3.connect(db_path)
    in_profiles = db.execute(
        "SELECT COUNT(*) FROM filter f JOIN trailerprofile p"
        " ON p.customfilter_id = f.customfilter_id"
        " WHERE f.filter_by = 'is_movie'"
    ).fetchone()[0]
    in_view = db.execute(
        "SELECT filter_by, filter_value FROM filter WHERE customfilter_id = 12"
    ).fetchall()
    connection = db.execute(
        "SELECT filter_by, filter_value FROM filter WHERE customfilter_id = 9"
    ).fetchall()
    db.close()
    assert in_profiles == 0
    assert in_view == [("is_movie", "false")]
    # A condition that is not is_movie stays.
    assert connection == [("connection_id", "2")]


def test_the_season_folder_gives_the_season(upgraded):
    """R4: the season comes from the folder; the owner does not change."""
    db_path, _, _ = upgraded
    db = sqlite3.connect(db_path)
    rows = dict(
        (r[0], r[1:])
        for r in db.execute(
            "SELECT id, season_number, profile_id FROM download"
            " WHERE media_id = 4"
        )
    )
    movie_seasons = db.execute(
        "SELECT COUNT(*) FROM download WHERE media_id != 4"
        " AND season_number IS NOT NULL"
    ).fetchone()[0]
    db.close()
    assert rows == {14: (None, 2), 15: (2, 0)}
    assert movie_seasons == 0


def test_the_log_names_each_profile_and_the_review(upgraded):
    _, log, _ = upgraded
    assert "set the profile 'Movie Trailers' to movies, from its Is Movie filter" in log
    assert "set the profile 'TV Extras' to series, from its name" in log
    assert (
        "set the profile 'Sonarr Downloads' to series, from the connection"
        in log
    )
    assert "could not tell if the profile 'Everything'" in log
    assert "contradict each other" in log
    assert "#movie-or-series" in log
    assert "read the season of 1 series downloads" in log


def test_the_upgrade_starts_no_new_download(upgraded):
    """The movie profiles see the movies only, and the series profile owns
    the show trailer. Profile 5 (featurettes, search off) waits for TMDB,
    which is not work. The disabled profiles do nothing. The season file
    stays without an owner: no show-level profile takes it (R4).

    Movie C is pending for profiles 1 and 3 before the upgrade too: the
    v0.13.1 fixture has its trailer file gone. Nothing else is pending.
    """
    _, _, pending = upgraded
    assert pending == [[3, 1, "pending"], [3, 3, "pending"]]
