"""One condition inside a saved filter."""

from enum import Enum
from typing import Any, Self

from pydantic import field_validator, model_validator
from sqlmodel import Field

from database.models.base import AppSQLModel


class FilterCondition(Enum):
    # Boolean conditions
    EQUALS = "EQUALS"

    # Date conditions
    IS_AFTER = "IS_AFTER"
    IS_BEFORE = "IS_BEFORE"
    IN_THE_LAST = "IN_THE_LAST"
    NOT_IN_THE_LAST = "NOT_IN_THE_LAST"
    # EQUALS = "EQUALS"
    NOT_EQUALS = "NOT_EQUALS"

    # Number conditions
    GREATER_THAN = "GREATER_THAN"
    GREATER_THAN_EQUAL = "GREATER_THAN_EQUAL"
    LESS_THAN = "LESS_THAN"
    LESS_THAN_EQUAL = "LESS_THAN_EQUAL"
    # EQUALS = 'EQUALS',
    # NOT_EQUALS= 'NOT_EQUALS',

    # String conditions
    CONTAINS = "CONTAINS"
    NOT_CONTAINS = "NOT_CONTAINS"
    # EQUALS = 'EQUALS',
    # NOT_EQUALS= 'NOT_EQUALS',
    STARTS_WITH = "STARTS_WITH"
    NOT_STARTS_WITH = "NOT_STARTS_WITH"
    ENDS_WITH = "ENDS_WITH"
    NOT_ENDS_WITH = "NOT_ENDS_WITH"
    IS_EMPTY = "IS_EMPTY"
    IS_NOT_EMPTY = "IS_NOT_EMPTY"


BOOL_COLS = [
    "arr_monitored",
    "is_movie",
    "media_exists",
    "monitor",
]
# Virtual fields — NOT SQL columns. Evaluated from related download, video
# and file rows in the backend matches_filters and the frontend
# applyCustomFilter. Every download field uses ANY semantics: the media
# matches when AT LEAST ONE of its downloads matches the condition.
# `has_videos` (Phase 9, H9) is true when the media has at least one row in
# the `mediavideo` table. It replaces the IS_EMPTY / IS_NOT_EMPTY filters
# on the dropped `youtube_trailer_id` column.
VIRTUAL_BOOL_COLS = [
    "has_downloads",
    "download_file_missing",
    "has_unknown_profile_download",
    "has_videos",
]
VIRTUAL_INT_COLS = [
    "download_count",
    "download_profile",
    "download_resolution",
]
VIRTUAL_DATE_COLS = ["download_added_at"]
# The type of a download: 'trailer', 'teaser', 'featurette', ... (Phase 9).
VIRTUAL_STR_COLS = ["download_video_type"]

# View-only fields. A profile (TRAILER) filter must not use them: a profile
# that filters on its own output is circular — it would stop matching the
# media as soon as it downloads a trailer for it.
VIEW_ONLY_COLS = set(
    VIRTUAL_BOOL_COLS + VIRTUAL_INT_COLS + VIRTUAL_DATE_COLS + VIRTUAL_STR_COLS
)

# The tags of a media item (#491). The value is the id of a tag, so a view
# keeps working when the user renames the tag. A view that uses a deleted
# tag matches nothing (wargame W1).
TAG_COLS = ["tags"]
# Tags are not in a profile filter YET. The circular argument above does
# NOT apply to tags: a tag is input from the user, not an output of the
# download engine. Tags Stage 2 (plans/track-tags.md, with v0.15.0) lets a
# profile filter on them. Do not move tags into VIEW_ONLY_COLS.
PROFILE_DEFERRED_COLS = set(TAG_COLS)
# Fields that a profile setting replaced (Phase 10). A profile is for
# movies or for series (`for_movies`), and it matches only media of its
# kind before its filter is read. A view filter still uses `is_movie`.
PROFILE_REPLACED_COLS = {"is_movie"}

INT_COLS = [
    "arr_id",
    "connection_id",
    "id",
    "runtime",
    "season_count",
    "tmdb_id",
    "tvdb_id",
    "year",
]
STR_COLS = [
    "clean_title",
    "folder_path",
    "imdb_id",
    "language",
    "media_filename",
    "overview",
    "studio",
    "title",
    "title_slug",
    "txdb_id",
]
DATE_COLS = ["added_at", "downloaded_at", "updated_at"]
FILE_COLS = ["has_file", "has_folder"]

ALL_COLS = (
    BOOL_COLS
    + VIRTUAL_BOOL_COLS
    + VIRTUAL_INT_COLS
    + VIRTUAL_DATE_COLS
    + VIRTUAL_STR_COLS
    + INT_COLS
    + STR_COLS
    + DATE_COLS
    + FILE_COLS
    + TAG_COLS
)


def validate_view_only_fields(filter_type, filters) -> None:
    """Reject view-only fields on a profile (TRAILER) filter.

    Args:
        filter_type: The FilterType of the parent custom filter.
        filters: The filters to check. Each needs a ``filter_by``.

    Raises:
        ValueError: If a profile filter uses a view-only field.
    """
    if getattr(filter_type, "value", filter_type) != "TRAILER":
        return
    deferred = sorted(
        {f.filter_by for f in filters if f.filter_by in PROFILE_DEFERRED_COLS}
    )
    if deferred:
        raise ValueError(
            f"A Trailer Profile cannot filter on {', '.join(deferred)} yet."
            " Use tags in a view filter instead."
        )
    if any(f.filter_by in PROFILE_REPLACED_COLS for f in filters):
        raise ValueError(
            "A Trailer Profile does not filter on is_movie. Set the profile"
            " to Movies or Series instead."
        )
    used = sorted(
        {f.filter_by for f in filters if f.filter_by in VIEW_ONLY_COLS}
    )
    if not used:
        return
    raise ValueError(
        f"Download filters were removed from Trailer Profiles:"
        f" {', '.join(used)}. The download engine already skips media"
        " that have a download for the profile, so a profile does not"
        " need a download filter. Use these fields in a view filter"
        " instead."
    )


def _validate_bool_filter(filter: "Filter") -> None:
    """
    Validate boolean filter.
    """
    if filter.filter_condition != FilterCondition.EQUALS:
        raise ValueError(
            f"Invalid filter_condition for {filter.filter_by}:"
            f" {filter.filter_condition}. Valid value: EQUALS"
        )
    if filter.filter_value.lower() not in ["true", "false"]:
        raise ValueError(
            f"Invalid filter_value for {filter.filter_by}:"
            f" {filter.filter_value}. Valid values are: true, false"
        )


def _validate_int_filter(filter: "Filter") -> None:
    """
    Validate integer filter.
    """
    if filter.filter_condition not in [
        FilterCondition.GREATER_THAN,
        FilterCondition.GREATER_THAN_EQUAL,
        FilterCondition.LESS_THAN,
        FilterCondition.LESS_THAN_EQUAL,
        FilterCondition.EQUALS,
        FilterCondition.NOT_EQUALS,
    ]:
        raise ValueError(
            f"Invalid filter_condition for {filter.filter_by}:"
            f" {filter.filter_condition}. Valid values: "
            "GREATER_THAN, GREATER_THAN_EQUAL, LESS_THAN, "
            "LESS_THAN_EQUAL, EQUALS, NOT_EQUALS"
        )
    try:
        int(filter.filter_value)
    except ValueError:
        raise ValueError(
            f"Invalid filter_value for {filter.filter_by}:"
            f" {filter.filter_value}. Must be an integer."
        )


def _validate_str_filter(filter: "Filter") -> None:
    """
    Validate string filter.
    """
    if filter.filter_condition not in [
        FilterCondition.EQUALS,
        FilterCondition.NOT_EQUALS,
        FilterCondition.CONTAINS,
        FilterCondition.NOT_CONTAINS,
        FilterCondition.STARTS_WITH,
        FilterCondition.NOT_STARTS_WITH,
        FilterCondition.ENDS_WITH,
        FilterCondition.NOT_ENDS_WITH,
        FilterCondition.IS_EMPTY,
        FilterCondition.IS_NOT_EMPTY,
    ]:
        raise ValueError(
            f"Invalid filter_condition for {filter.filter_by}:"
            f" {filter.filter_condition}. Valid values: "
            "EQUALS, NOT_EQUALS, CONTAINS, NOT_CONTAINS, "
            "STARTS_WITH, NOT_STARTS_WITH, ENDS_WITH, "
            "NOT_ENDS_WITH, IS_EMPTY, IS_NOT_EMPTY"
        )
    if filter.filter_condition not in [
        FilterCondition.IS_EMPTY,
        FilterCondition.IS_NOT_EMPTY,
    ]:
        if not isinstance(filter.filter_value, str):
            raise ValueError(
                f"Invalid filter_value for {filter.filter_by}:"
                f" {filter.filter_value}. Must be a string."
            )
        if not filter.filter_value:
            raise ValueError(
                f"Invalid filter_value for {filter.filter_by}:"
                f" {filter.filter_value}. Must be a non-empty string."
            )


def _validate_date_filter(filter: "Filter") -> None:
    """
    Validate date filter.
    """
    if filter.filter_condition not in [
        FilterCondition.IS_AFTER,
        FilterCondition.IS_BEFORE,
        FilterCondition.IN_THE_LAST,
        FilterCondition.NOT_IN_THE_LAST,
        FilterCondition.EQUALS,
        FilterCondition.NOT_EQUALS,
    ]:
        raise ValueError(
            f"Invalid filter_condition for {filter.filter_by}:"
            f" {filter.filter_condition}. Valid values: "
            "IS_AFTER, IS_BEFORE, IN_THE_LAST, NOT_IN_THE_LAST"
        )
    if filter.filter_condition in [
        FilterCondition.IN_THE_LAST,
        FilterCondition.NOT_IN_THE_LAST,
    ]:
        try:
            int(filter.filter_value)
        except ValueError:
            raise ValueError(
                f"Invalid filter_value for {filter.filter_by}:"
                f" {filter.filter_value}. Must be an integer."
            )
        if int(filter.filter_value) < 0:
            raise ValueError(
                f"Invalid filter_value for {filter.filter_by}:"
                f" {filter.filter_value}. Must be a positive integer."
            )
    if filter.filter_condition in [
        FilterCondition.IS_AFTER,
        FilterCondition.IS_BEFORE,
        FilterCondition.EQUALS,
        FilterCondition.NOT_EQUALS,
    ]:
        if not isinstance(filter.filter_value, str):
            raise ValueError(
                f"Invalid filter_value for {filter.filter_by}:"
                f" {filter.filter_value}. Must be a date string."
            )
        if not filter.filter_value:
            raise ValueError(
                f"Invalid filter_value for {filter.filter_by}:"
                f" {filter.filter_value}. Must be a non-empty date string."
            )
        try:
            # Assuming filter_value is a date string
            from datetime import datetime

            datetime.strptime(filter.filter_value, "%Y-%m-%d")
        except ValueError:
            raise ValueError(
                f"Invalid filter_value for {filter.filter_by}:"
                f" {filter.filter_value}. Must be a date string in YYYY-MM-DD"
                " format."
            )


def _validate_tag_filter(filter: "Filter") -> None:
    """
    Validate tag filter. The value is the id of a tag.
    """
    if filter.filter_condition not in [
        FilterCondition.CONTAINS,
        FilterCondition.NOT_CONTAINS,
        FilterCondition.IS_EMPTY,
        FilterCondition.IS_NOT_EMPTY,
    ]:
        raise ValueError(
            f"Invalid filter_condition for {filter.filter_by}:"
            f" {filter.filter_condition}. Valid values: "
            "CONTAINS, NOT_CONTAINS, IS_EMPTY, IS_NOT_EMPTY"
        )
    if filter.filter_condition in [
        FilterCondition.IS_EMPTY,
        FilterCondition.IS_NOT_EMPTY,
    ]:
        return
    # Only the plain form of an id: '12'. Python int() also takes '1_0',
    # '01' and ' 1 ', which the frontend reads as no tag or as a deleted
    # tag, because it compares the text with the id (#769 review).
    value = str(filter.filter_value)
    if not (value.isascii() and value.isdigit()) or value != str(int(value)):
        raise ValueError(
            f"Invalid filter_value for {filter.filter_by}:"
            f" {filter.filter_value}. Must be the id of a tag."
        )
    if int(value) <= 0:
        raise ValueError(
            f"Invalid filter_value for {filter.filter_by}:"
            f" {filter.filter_value}. Must be the id of a tag."
        )


def _validate_file_filter(filter: "Filter") -> None:
    """
    Validate file/folder filter.
    """
    if filter.filter_condition not in [
        FilterCondition.EQUALS,
        FilterCondition.NOT_EQUALS,
        FilterCondition.CONTAINS,
        FilterCondition.NOT_CONTAINS,
        FilterCondition.STARTS_WITH,
        FilterCondition.NOT_STARTS_WITH,
        FilterCondition.ENDS_WITH,
        FilterCondition.NOT_ENDS_WITH,
    ]:
        raise ValueError(
            f"Invalid filter_condition for {filter.filter_by}:"
            f" {filter.filter_condition}. Valid values: "
            "EQUALS, NOT_EQUALS, CONTAINS, NOT_CONTAINS, "
            "STARTS_WITH, NOT_STARTS_WITH, ENDS_WITH, "
            "NOT_ENDS_WITH"
        )
    if not isinstance(filter.filter_value, str):
        raise ValueError(
            f"Invalid filter_value for {filter.filter_by}:"
            f" {filter.filter_value}. Must be a string."
        )
    if not filter.filter_value:
        raise ValueError(
            f"Invalid filter_value for {filter.filter_by}:"
            f" {filter.filter_value}. Must be a non-empty string."
        )


class _FilterBase(AppSQLModel):
    """
    Base model for Filter.\n
    Note: \n
        🚨DO NOT USE THIS CLASS DIRECTLY.🚨 \n
    👉Use :class:`Filter` for working with database.👈 \n
    👉Use :class:`FilterCreate` to create/update filters.👈 \n
    👉Use :class:`FilterRead` to read the data.👈
    """

    filter_by: str
    """Column name to filter by"""
    filter_condition: FilterCondition
    """Filter condition"""
    filter_value: str
    """Value to filter by"""


class Filter(_FilterBase, table=True):
    """
    Database model for Filter.\n
    Note: \n
        🚨DO NOT USE THIS CLASS OUTSIDE OF DATABASE MANAGER.🚨 \n
    👉Use :class:`FilterCreate` to create/update filters.👈 \n
    👉Use :class:`FilterRead` to read the data.👈
    """

    id: int | None = Field(default=None, primary_key=True)

    customfilter_id: int | None = Field(
        default=None, foreign_key="customfilter.id", ondelete="CASCADE"
    )
    # customfilter: "CustomFilter" = Relationship(back_populates="filters")

    @classmethod
    def model_validate(
        cls,
        obj: "Filter | FilterCreate | FilterRead | dict[str, Any]",
        *,
        strict: bool | None = None,
        from_attributes: bool | None = None,
        context: dict[str, Any] | None = None,
        update: dict[str, Any] | None = None,
    ) -> "Filter":
        """
        Validate the Filter model. \n
        This method ensures that the nested models are validated
        correctly before validating the Filter itself.
        """
        if isinstance(obj, cls):
            # If obj is already a Filter instance, return it
            return obj
        return super().model_validate(
            obj,
            strict=strict,
            from_attributes=from_attributes,
            context=context,
            update=update,
        )

    @field_validator("filter_by", mode="after")
    @classmethod
    def validate_filter_by(cls, value: str):
        value = value.strip()
        if not value:
            raise ValueError("filter_by cannot be empty or whitespace.")
        if value not in ALL_COLS:
            raise ValueError(
                f"Invalid filter_by value: {value}. "
                f"Valid values are: {ALL_COLS}"
            )
        return value

    @model_validator(mode="after")
    def validate_filter_condition_for_filter_by(self) -> Self:
        filter_by = self.filter_by
        # Boolean conditions (real columns and virtual fields)
        if filter_by in BOOL_COLS or filter_by in VIRTUAL_BOOL_COLS:
            _validate_bool_filter(self)
            return self
        # Integer conditions (real columns and virtual fields)
        if filter_by in INT_COLS or filter_by in VIRTUAL_INT_COLS:
            _validate_int_filter(self)
            return self
        # String conditions (real columns and virtual fields)
        if filter_by in STR_COLS or filter_by in VIRTUAL_STR_COLS:
            _validate_str_filter(self)
            return self
        # Date conditions (real columns and virtual fields)
        if filter_by in DATE_COLS or filter_by in VIRTUAL_DATE_COLS:
            _validate_date_filter(self)
            return self
        # File/Folder conditions
        if filter_by in FILE_COLS:
            _validate_file_filter(self)
            return self
        # Tag conditions
        if filter_by in TAG_COLS:
            _validate_tag_filter(self)
        return self


class FilterCreate(_FilterBase):
    """
    Model for creating/updating Filter.
    """

    id: int | None = None
    customfilter_id: int | None = None
    # customfilter: Optional["CustomFilterCreate"] = None


class FilterRead(_FilterBase):
    """
    Model for reading Filter.
    """

    id: int
    customfilter_id: int
