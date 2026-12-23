"""Add `ignored` to downloads

A person can say that a file found on disk is not a trailer or extra for
Trailarr, for example a special in an `Extras` folder. The row stays, so
the next files scan does not add the file again. No profile claims an
ignored row, and the "no profile" warning leaves it out.

Every existing row gets `ignored = 0`, so nothing changes on upgrade.

Revision ID: 7c4e2b91d5a3
Revises: 221e34808e3c
Create Date: 2026-12-23 09:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "7c4e2b91d5a3"
down_revision: Union[str, None] = "221e34808e3c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("download", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "ignored",
                sa.Boolean(),
                server_default="0",
                nullable=False,
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("download", schema=None) as batch_op:
        batch_op.drop_column("ignored")
