"""The key of a known video takes the season (Phase 10, refresh note R2)

A known video was unique on `(media_id, video_id)`. TMDB can list the same
video for a show and for one of its seasons, or for two seasons, and the
second row then raised on the key. The key is now `(media_id, season,
video_id)`: a season trailer that is also the show trailer is a correct
candidate for both units.

SQLite treats two NULL values as different in a unique key, so a plain
unique key on the three columns would allow two rows of one show video.
The key is a unique index on `coalesce(season, -1)` instead.

The migration changes no row. Before Phase 10 every row has no season.

Revision ID: 221e34808e3c
Revises: c0ed75f97373
Create Date: 2026-12-06 18:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "221e34808e3c"
down_revision: Union[str, None] = "c0ed75f97373"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEW_KEY = "uq_mediavideo_media_season_video"
OLD_KEY = "uq_mediavideo_media_video"


def upgrade() -> None:
    op.execute("PRAGMA foreign_keys=OFF")
    # The old key is part of the table definition, so SQLite drops it only
    # with a rebuild of the table.
    with op.batch_alter_table("mediavideo", recreate="always") as batch_op:
        batch_op.drop_constraint(OLD_KEY, type_="unique")
    op.execute(
        f"CREATE UNIQUE INDEX {NEW_KEY} ON mediavideo"
        " (media_id, coalesce(season, -1), video_id)"
    )
    op.execute("PRAGMA foreign_keys=ON")


def downgrade() -> None:
    op.execute("PRAGMA foreign_keys=OFF")
    # The old key allows one row for each video of a media item. Keep the
    # row of the show (no season) when there is one, else the oldest row.
    op.execute(
        "DELETE FROM mediavideo WHERE id NOT IN ("
        " SELECT id FROM ("
        "  SELECT id, ROW_NUMBER() OVER ("
        "   PARTITION BY media_id, video_id"
        "   ORDER BY season IS NOT NULL, id"
        "  ) AS n FROM mediavideo"
        " ) WHERE n = 1"
        ")"
    )
    op.execute(f"DROP INDEX IF EXISTS {NEW_KEY}")
    with op.batch_alter_table("mediavideo", recreate="always") as batch_op:
        batch_op.create_unique_constraint(OLD_KEY, ["media_id", "video_id"])
    op.execute("PRAGMA foreign_keys=ON")
