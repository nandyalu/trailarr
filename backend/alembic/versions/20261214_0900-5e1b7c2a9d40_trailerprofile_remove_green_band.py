"""Add `remove_green_band` to the trailer profile

A profile can now cut the green "approved for all audiences" card from the
start of each trailer that it downloads. The setting is off for every
profile, so an upgrade changes no download.

Revision ID: 5e1b7c2a9d40
Revises: 221e34808e3c
Create Date: 2026-12-14 09:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "5e1b7c2a9d40"
down_revision: Union[str, None] = "221e34808e3c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("trailerprofile", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "remove_green_band",
                sa.Boolean(),
                server_default="0",
                nullable=False,
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("trailerprofile", schema=None) as batch_op:
        batch_op.drop_column("remove_green_band")
