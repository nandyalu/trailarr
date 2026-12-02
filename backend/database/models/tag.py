"""A tag that the user puts on media items (#491).

Tags are user-owned state (cross-phase invariant 6): no background task
writes, renames or deletes a tag, or adds it to a media item or takes it
off. Only the user does that, through the API.

A tag belongs to the user, not to a connection. A media item that Radarr or
Sonarr removes and that stays as a Plex-only item keeps its tags, because
the row stays. When a media item is deleted, its `media_tag` rows go with it
(cascade), and the tag stays.
"""

from datetime import datetime, timezone

from pydantic import field_validator
from sqlalchemy import Column, String
from sqlmodel import Field

from database.models.base import AppSQLModel

# The longest name a tag can have. A tag is a short label on a card.
TAG_NAME_MAX_LENGTH = 50


def get_current_time():
    return datetime.now(timezone.utc)


def normalize_tag_name(name: str) -> str:
    """Trim a tag name and change each run of spaces to one space.

    Two names that differ only in spaces are the same tag, so the user does
    not get two "reviewed" tags (wargame W5). The case of the letters is
    kept, and the database compares names with no attention to case.

    Raises:
        ValueError: If the name is not text, is empty, or is too long.
    """
    # The validator runs before the type check, so refuse a number, null
    # or a list here. `str(None)` made a tag named 'None' (#769 review).
    if not isinstance(name, str):
        raise ValueError("A tag name must be text.")
    normalized = " ".join(name.split())
    if not normalized:
        raise ValueError("A tag name cannot be empty.")
    if len(normalized) > TAG_NAME_MAX_LENGTH:
        raise ValueError(
            f"A tag name can have at most {TAG_NAME_MAX_LENGTH} characters."
        )
    return normalized


def tag_name_key(name: str) -> str:
    """The key that makes two tag names one tag: the name in lower case.

    Python `str.lower()` and JavaScript `toLowerCase()` both use the
    Unicode case mapping, so 'Été' and 'été' are one tag in the database
    and in the dialogs. SQLite `NOCASE` folds only ASCII letters, so the
    rule cannot live in a collation (#769 review).
    """
    return normalize_tag_name(name).lower()


class _TagBase(AppSQLModel):
    """
    Base model for Tag.\n
    Note: \n
        🚨DO NOT USE THIS CLASS DIRECTLY.🚨 \n
    👉Use :class:`TagCreate` to create or rename a tag.👈 \n
    👉Use :class:`TagRead` to read the data.👈
    """

    name: str

    @field_validator("name", mode="before")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return normalize_tag_name(value)


class Tag(_TagBase, table=True):
    """
    Database model for Tag.\n
    Note: \n
        🚨DO NOT USE THIS CLASS OUTSIDE OF DATABASE MANAGER.🚨 \n
    """

    # AUTOINCREMENT: SQLite never gives a new tag the id of a deleted one.
    # A saved view filter stores the tag id, so a reused id would make the
    # filter of a deleted tag match the new tag (wargame W1, #769 review).
    __table_args__ = {"sqlite_autoincrement": True}

    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(
        sa_column=Column(String(TAG_NAME_MAX_LENGTH), nullable=False)
    )
    # `tag_name_key(name)`: 'Reviewed' and 'reviewed' are one tag (W5).
    name_key: str = Field(sa_column=Column(String, unique=True, nullable=False))
    added_at: datetime = Field(default_factory=get_current_time)


class TagCreate(_TagBase):
    """Model for creating or renaming a tag."""


class TagRead(_TagBase):
    """Model for reading a tag."""

    id: int
    # How many media items have the tag.
    media_count: int = 0
    added_at: datetime


class MediaTag(AppSQLModel, table=True):
    """One tag on one media item."""

    __tablename__ = "media_tag"  # type: ignore[assignment]

    media_id: int = Field(
        foreign_key="media.id", ondelete="CASCADE", primary_key=True
    )
    tag_id: int = Field(
        foreign_key="tag.id", ondelete="CASCADE", primary_key=True, index=True
    )
