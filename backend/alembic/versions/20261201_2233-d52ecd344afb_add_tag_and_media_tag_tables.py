"""Add the tag and media_tag tables (#491)

A user puts tags on media items, such as "Reviewed", to record what they
know about their own library. A tag name is unique with no attention to
case, so "Reviewed" and "reviewed" are one tag. `name_key` holds the name
in lower case for this rule, because SQLite NOCASE folds only ASCII.

The tag table uses AUTOINCREMENT, so SQLite never gives a new tag the id
of a deleted one. A saved view filter stores the tag id.

The tables are new, so no table is copied. The index on `media_tag.tag_id`
lets a tag count and a tag delete read only the rows of that tag. The
primary key (media_id, tag_id) covers the reads by media item.

Revision ID: d52ecd344afb
Revises: a7c2e9d41b63
Create Date: 2026-12-01 22:33:45.875956

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel.sql.sqltypes


# revision identifiers, used by Alembic.
revision: str = 'd52ecd344afb'
down_revision: Union[str, None] = 'a7c2e9d41b63'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'tag',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=50), nullable=False),
        sa.Column('name_key', sa.String(), nullable=False),
        sa.Column(
            'added_at', sqlmodel.sql.sqltypes.UTCDateTime(), nullable=False
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('tag_pkc')),
        sa.UniqueConstraint('name_key', name=op.f('uq_tag_name_key')),
        sqlite_autoincrement=True,
    )
    op.create_table(
        'media_tag',
        sa.Column('media_id', sa.Integer(), nullable=False),
        sa.Column('tag_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ['media_id'],
            ['media.id'],
            name=op.f('fk_media_tag_media_id_media'),
            ondelete='CASCADE',
        ),
        sa.ForeignKeyConstraint(
            ['tag_id'],
            ['tag.id'],
            name=op.f('fk_media_tag_tag_id_tag'),
            ondelete='CASCADE',
        ),
        sa.PrimaryKeyConstraint(
            'media_id', 'tag_id', name=op.f('media_tag_pkc')
        ),
    )
    op.create_index(
        op.f('ix_media_tag_tag_id'), 'media_tag', ['tag_id'], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f('ix_media_tag_tag_id'), table_name='media_tag')
    op.drop_table('media_tag')
    op.drop_table('tag')
