"""Movie and series profiles, and the season of a download (Phase 10)

A profile is now for movies or for series. The migration gives every
profile its kind, in this order:

1. The `Is Movie` conditions of its filter. The default profiles have one.
2. The `Connection` conditions of its filter, when the connection is a
   Radarr (movies) or a Sonarr (series).
3. The words in its name: movie or film, or series, TV, show or season.

The `Is Movie` conditions are then removed from every profile filter: the
kind of the profile does their work now. A view filter keeps them.

A profile that none of these decides is set to movies, disabled, and
marked for review (wargame W2). This is the breaking change of v0.15.0:
disabling it starts no download that the person did not want. Its
conditions could also contradict each other, so that it matched nothing.
It is disabled in that case too, because without them it would match
every movie.

Each download that is in a season folder of a series gets that season
number (refresh note R4). Its owner does not change, so the upgrade
starts no download.

Revision ID: c0ed75f97373
Revises: d52ecd344afb
Create Date: 2026-12-06 12:00:00.000000

"""
import re
from pathlib import PurePosixPath, PureWindowsPath
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from app_logger import ModuleLogger


# revision identifiers, used by Alembic.
revision: str = 'c0ed75f97373'
down_revision: Union[str, None] = 'd52ecd344afb'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

logger = ModuleLogger("AlembicMigrations")

REVIEW_DOCS = (
    "https://nandyalu.github.io/trailarr/user-guide/settings/profiles/"
    "#movie-or-series"
)

# Whole words only: 'Showcase' is not a show, and 'Filmore' is not a film.
_MOVIE_WORDS = re.compile(r"\b(movie|movies|film|films)\b", re.IGNORECASE)
_SERIES_WORDS = re.compile(
    r"\b(series|tv|show|shows|season|seasons)\b", re.IGNORECASE
)
# A season folder: 'Season 1', 'Season 01', 'season01', 'S01'. Kept here,
# not imported, so that the migration reads the same way in every future
# version of the code.
_SEASON_FOLDER = re.compile(r"^(?:season\s*(\d{1,3})|s(\d{1,3}))$", re.I)


def _from_is_movie(filters) -> tuple[bool | None, bool]:
    """The kind that the `Is Movie` conditions say.

    Returns:
        tuple[bool | None, bool]: The kind (True for movies) or None, and
            whether the conditions contradict each other.
    """
    kinds = set()
    for f in filters:
        if f.filter_by != "is_movie":
            continue
        value = (f.filter_value or "").strip().lower() == "true"
        if f.filter_condition == "NOT_EQUALS":
            value = not value
        elif f.filter_condition != "EQUALS":
            continue
        kinds.add(value)
    if len(kinds) > 1:
        return None, True
    return (kinds.pop() if kinds else None), False


def _from_connection(filters, arr_types: dict[str, str]) -> bool | None:
    """The kind that the `Connection` conditions say, when each one names
    a Radarr or a Sonarr, and they agree."""
    kinds = set()
    for f in filters:
        if f.filter_by != "connection_id" or f.filter_condition != "EQUALS":
            continue
        arr_type = arr_types.get((f.filter_value or "").strip())
        if arr_type == "RADARR":
            kinds.add(True)
        elif arr_type == "SONARR":
            kinds.add(False)
    return kinds.pop() if len(kinds) == 1 else None


def _from_name(name: str) -> bool | None:
    """The kind that the name says, when it names one kind only."""
    movie = bool(_MOVIE_WORDS.search(name or ""))
    series = bool(_SERIES_WORDS.search(name or ""))
    if movie == series:
        return None
    return movie


def _classify_profiles(conn) -> None:
    arr_types = {
        str(row.id): (row.arr_type or "").upper()
        for row in conn.execute(
            sa.text("SELECT id, arr_type FROM connection")
        ).fetchall()
    }
    profiles = conn.execute(
        sa.text(
            """
            SELECT p.id, p.enabled, p.customfilter_id, cf.filter_name
            FROM trailerprofile p
            LEFT JOIN customfilter cf ON cf.id = p.customfilter_id
            """
        )
    ).fetchall()
    for profile in profiles:
        name = profile.filter_name or f"#{profile.id}"
        filters = conn.execute(
            sa.text(
                "SELECT filter_by, filter_condition, filter_value"
                " FROM filter WHERE customfilter_id = :cf"
            ),
            {"cf": profile.customfilter_id},
        ).fetchall()

        for_movies, contradicts = _from_is_movie(filters)
        source = "its Is Movie filter"
        if for_movies is None and not contradicts:
            for_movies = _from_connection(filters, arr_types)
            source = "the connection in its filter"
        if for_movies is None and not contradicts:
            for_movies = _from_name(name)
            source = "its name"

        conn.execute(
            sa.text(
                "DELETE FROM filter WHERE customfilter_id = :cf"
                " AND filter_by = 'is_movie'"
            ),
            {"cf": profile.customfilter_id},
        )

        if for_movies is None:
            conn.execute(
                sa.text(
                    "UPDATE trailerprofile SET for_movies = 1, enabled = 0,"
                    " needs_review = 1 WHERE id = :id"
                ),
                {"id": profile.id},
            )
            reason = (
                "its Is Movie conditions contradict each other"
                if contradicts
                else "nothing in its filter or name says which"
            )
            logger.warning(
                f"Trailarr could not tell if the profile '{name}' is for"
                f" movies or for series, because {reason}. Trailarr set it"
                " to movies and disabled it. Open the profile, choose movies"
                " or series, and enable it again. See"
                f" {REVIEW_DOCS}."
            )
            continue

        conn.execute(
            sa.text("UPDATE trailerprofile SET for_movies = :m WHERE id = :id"),
            {"m": 1 if for_movies else 0, "id": profile.id},
        )
        kind = "movies" if for_movies else "series"
        logger.info(
            f"Trailarr set the profile '{name}' to {kind}, from {source}."
        )


def _season_from_path(path: str, base_folder: str | None) -> int | None:
    """The season of the last season folder in a path, or None.

    Season 0 (specials) is not a unit, so it gives None. Only the folders
    below the folder of the media item count: a library at `/mnt/s1/tv`
    does not make every trailer a season 1 trailer.
    """
    flavor = (
        PureWindowsPath
        if "\\" in path or "\\" in (base_folder or "")
        else PurePosixPath
    )
    folder = flavor(path).parent
    if base_folder:
        try:
            folder = folder.relative_to(flavor(base_folder))
        except ValueError:
            pass
    for part in reversed(folder.parts):
        match = _SEASON_FOLDER.match(part.strip())
        if match:
            season = int(match.group(1) or match.group(2))
            return season or None
    return None


def _backfill_season_numbers(conn) -> None:
    rows = conn.execute(
        sa.text(
            """
            SELECT d.id, d.path, m.folder_path
            FROM download d
            JOIN media m ON m.id = d.media_id
            WHERE m.is_movie = 0
            """
        )
    ).fetchall()
    changed = 0
    for row in rows:
        season = _season_from_path(row.path or "", row.folder_path)
        if season is None:
            continue
        conn.execute(
            sa.text("UPDATE download SET season_number = :s WHERE id = :id"),
            {"s": season, "id": row.id},
        )
        changed += 1
    if changed:
        logger.info(
            f"Trailarr read the season of {changed} series downloads from"
            " their folders."
        )


def upgrade() -> None:
    op.execute("PRAGMA foreign_keys=OFF")

    with op.batch_alter_table("trailerprofile", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "for_movies", sa.Boolean(), server_default="1", nullable=False
            )
        )
        batch_op.add_column(
            sa.Column(
                "per_season", sa.Boolean(), server_default="0", nullable=False
            )
        )
        batch_op.add_column(
            sa.Column(
                "needs_review",
                sa.Boolean(),
                server_default="0",
                nullable=False,
            )
        )
    with op.batch_alter_table("download", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("season_number", sa.Integer(), nullable=True)
        )
        batch_op.create_index(
            "ix_download_season_number", ["season_number"], unique=False
        )

    conn = op.get_bind()
    _classify_profiles(conn)
    _backfill_season_numbers(conn)

    op.execute("PRAGMA foreign_keys=ON")


def downgrade() -> None:
    op.execute("PRAGMA foreign_keys=OFF")

    # The removed `Is Movie` conditions come back from the kind, so that
    # the older version matches the same media.
    conn = op.get_bind()
    for row in conn.execute(
        sa.text("SELECT customfilter_id, for_movies FROM trailerprofile")
    ).fetchall():
        conn.execute(
            sa.text(
                "INSERT INTO filter"
                " (filter_by, filter_condition, filter_value, customfilter_id)"
                " VALUES ('is_movie', 'EQUALS', :v, :cf)"
            ),
            {"v": "true" if row.for_movies else "false", "cf": row.customfilter_id},
        )

    with op.batch_alter_table("download", schema=None) as batch_op:
        batch_op.drop_index("ix_download_season_number")
        batch_op.drop_column("season_number")
    with op.batch_alter_table("trailerprofile", schema=None) as batch_op:
        batch_op.drop_column("needs_review")
        batch_op.drop_column("per_season")
        batch_op.drop_column("for_movies")

    op.execute("PRAGMA foreign_keys=ON")
