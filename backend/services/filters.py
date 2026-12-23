"""Decide whether a media item matches a filter.

A custom filter is a list of conditions on the fields of a media row. The
same matching runs for a saved view and for the filters of a trailer
profile.
"""

from datetime import datetime
from database.manager import filefolderinfo as files_manager
import database.manager.mediavideo as video_manager
import database.manager.tag as tag_manager
from database.models.filefolderinfo import (
    FileFolderInfoRead,
    FileFolderType,
)
from database.models.filter import (
    VIRTUAL_BOOL_COLS,
    VIRTUAL_DATE_COLS,
    VIRTUAL_INT_COLS,
    VIRTUAL_STR_COLS,
    TAG_COLS,
    FilterCondition,
    FilterRead,
)
from database.models.media import MediaRead

# Virtual fields evaluated from the media's known video rows (Phase 9, H9)
VIDEO_COLS = frozenset({"has_videos"})
# Virtual fields evaluated from the media's download rows
DOWNLOAD_COLS = (
    frozenset(
        VIRTUAL_BOOL_COLS
        + VIRTUAL_INT_COLS
        + VIRTUAL_DATE_COLS
        + VIRTUAL_STR_COLS
    )
    - VIDEO_COLS
)


def _matches_boolean(media_value: bool, filter: FilterRead) -> bool:
    """Handle boolean comparisons."""
    if filter.filter_condition == FilterCondition.EQUALS:
        return media_value == (filter.filter_value.lower() == "true")
    elif filter.filter_condition == FilterCondition.NOT_EQUALS:
        return media_value != (filter.filter_value.lower() == "true")
    return False  # Unsupported condition for booleans


def _matches_number(media_value: float, filter: FilterRead) -> bool:
    """Handle numeric comparisons."""
    filter_value = float(filter.filter_value)
    if filter.filter_condition == FilterCondition.EQUALS:
        return media_value == filter_value
    elif filter.filter_condition == FilterCondition.NOT_EQUALS:
        return media_value != filter_value
    elif filter.filter_condition == FilterCondition.GREATER_THAN:
        return media_value > filter_value
    elif filter.filter_condition == FilterCondition.GREATER_THAN_EQUAL:
        return media_value >= filter_value
    elif filter.filter_condition == FilterCondition.LESS_THAN:
        return media_value < filter_value
    elif filter.filter_condition == FilterCondition.LESS_THAN_EQUAL:
        return media_value <= filter_value
    return False  # Unsupported condition for numbers


def _matches_datetime(media_value: datetime, filter: FilterRead) -> bool:
    """Handle datetime comparisons."""
    if filter.filter_condition in {
        FilterCondition.IN_THE_LAST,
        FilterCondition.NOT_IN_THE_LAST,
    }:
        # Days BEFORE today, so a date 30 days ago gives 30 (not -30).
        # The old subtraction ran the other way, which made IN_THE_LAST
        # match every past date and NOT_IN_THE_LAST match none.
        days_ago = (datetime.now().date() - media_value.date()).days
        if filter.filter_condition == FilterCondition.IN_THE_LAST:
            return days_ago < int(filter.filter_value)
        elif filter.filter_condition == FilterCondition.NOT_IN_THE_LAST:
            return days_ago > int(filter.filter_value)
    else:
        try:
            filter_date = datetime.strptime(filter.filter_value, "%Y-%m-%d")
        except ValueError:
            return False  # Invalid date format in filter_value

        if filter.filter_condition == FilterCondition.EQUALS:
            return media_value.date() == filter_date.date()
        elif filter.filter_condition == FilterCondition.NOT_EQUALS:
            return media_value.date() != filter_date.date()
        elif filter.filter_condition == FilterCondition.IS_AFTER:
            return media_value.date() > filter_date.date()
        elif filter.filter_condition == FilterCondition.IS_BEFORE:
            return media_value.date() < filter_date.date()
    return False  # Unsupported condition for dates


def _matches_string(media_value: str, filter: FilterRead) -> bool:
    """Handle string comparisons."""
    filter_value = filter.filter_value
    if filter.filter_condition == FilterCondition.EQUALS:
        return media_value == filter_value
    elif filter.filter_condition == FilterCondition.NOT_EQUALS:
        return media_value != filter_value
    elif filter.filter_condition == FilterCondition.CONTAINS:
        return filter_value in media_value
    elif filter.filter_condition == FilterCondition.NOT_CONTAINS:
        return filter_value not in media_value
    elif filter.filter_condition == FilterCondition.STARTS_WITH:
        return media_value.startswith(filter_value)
    elif filter.filter_condition == FilterCondition.NOT_STARTS_WITH:
        return not media_value.startswith(filter_value)
    elif filter.filter_condition == FilterCondition.ENDS_WITH:
        return media_value.endswith(filter_value)
    elif filter.filter_condition == FilterCondition.NOT_ENDS_WITH:
        return not media_value.endswith(filter_value)
    elif filter.filter_condition == FilterCondition.IS_EMPTY:
        return not media_value.strip()
    elif filter.filter_condition == FilterCondition.IS_NOT_EMPTY:
        return bool(media_value.strip())
    return False  # Unsupported condition for strings


def _matches_generic(media_value, filter: FilterRead) -> bool:
    """Handle generic comparisons for unsupported types."""
    if filter.filter_condition == FilterCondition.IS_EMPTY:
        return media_value is None
    elif filter.filter_condition == FilterCondition.IS_NOT_EMPTY:
        return media_value is not None
    return False


def _matches_filter(media_value, filter: FilterRead) -> bool:
    """Check if a single media value matches a filter."""

    if isinstance(media_value, bool):
        return _matches_boolean(media_value, filter)
    elif isinstance(media_value, (int, float)):
        return _matches_number(media_value, filter)
    elif isinstance(media_value, datetime):
        return _matches_datetime(media_value, filter)
    elif isinstance(media_value, str):
        return _matches_string(media_value, filter)
    else:
        return _matches_generic(media_value, filter)


def _matches_file_filter(
    files: list[FileFolderInfoRead], filter: FilterRead
) -> bool:
    """Check if the media item has an associated file."""
    # Determine required type based on filter
    required_type = FileFolderType.FILE
    if filter.filter_by.lower() == "has_folder":
        required_type = FileFolderType.FOLDER
    # Check for matches in files
    for file in files:
        # Skip if type does not match
        if file.type != required_type:
            continue
        if _matches_string(file.name, filter):
            return True
    return False


def _matches_download_filter(media: MediaRead, filter: FilterRead) -> bool:
    """Evaluate a virtual download field against a media item.

    All fields use ANY semantics over the download rows: the media matches
    when at least one download matches the condition. Only active downloads
    (``file_exists=True``) count, except ``download_file_missing``, which
    exists to find media whose trailer file was deleted from disk.

    Args:
        media (MediaRead): The media item to check.
        filter (FilterRead): The filter to apply.
    Returns:
        bool: True if the media item matches the filter.
    """
    field = filter.filter_by
    active = [d for d in media.downloads if d.file_exists]

    if field == "has_downloads":
        return _matches_boolean(bool(active), filter)
    if field == "download_count":
        return _matches_number(len(active), filter)
    if field == "download_file_missing":
        missing = any(not d.file_exists for d in media.downloads)
        return _matches_boolean(missing, filter)
    if field == "has_unknown_profile_download":
        unknown = any(
            not d.profile_id and not getattr(d, "ignored", False)
            for d in active
        )
        return _matches_boolean(unknown, filter)
    if field == "download_profile":
        return any(_matches_number(d.profile_id, filter) for d in active)
    if field == "download_resolution":
        return any(_matches_number(d.resolution, filter) for d in active)
    if field == "download_added_at":
        return any(_matches_datetime(d.added_at, filter) for d in active)
    if field == "download_video_type":
        return any(_matches_string(d.video_type, filter) for d in active)
    return False


def _matches_tags(tag_ids: set[int], filter: FilterRead) -> bool:
    """Handle the `tags` filter (#491). The value is the id of a tag. A
    tag that was deleted is on no item, so CONTAINS matches nothing and
    NOT_CONTAINS matches everything (Tags wargame W1). The frontend
    `applyTagFilter` does the same."""
    condition = filter.filter_condition
    if condition == FilterCondition.IS_EMPTY:
        return not tag_ids
    if condition == FilterCondition.IS_NOT_EMPTY:
        return bool(tag_ids)
    try:
        tag_id = int(filter.filter_value)
    except (TypeError, ValueError):
        return condition == FilterCondition.NOT_CONTAINS
    if condition == FilterCondition.CONTAINS:
        return tag_id in tag_ids
    if condition == FilterCondition.NOT_CONTAINS:
        return tag_id not in tag_ids
    return False


def matches_filters(
    media: MediaRead,
    filters: list[FilterRead],
    *,
    tag_ids: set[int] | None = None,
) -> bool:
    """Check if a media item matches the given filters.
    Args:
        media (MediaRead): The media item to check.
        filters (list[FilterRead]): The list of filters to apply.
        tag_ids (set[int] | None): The tag ids of the media item, when the
            caller has them. None reads them when a filter needs them.
    Returns:
        bool: True if the media item matches all filters, False otherwise.
    """
    # Cache media files if fetched
    _files: list[FileFolderInfoRead] | None = None
    # Cache the known videos if fetched
    _has_videos: bool | None = None
    # Cache the tag ids if fetched
    _tag_ids: set[int] | None = tag_ids

    for filter in filters:
        # Virtual download fields, ANY semantics over the download rows
        if filter.filter_by in DOWNLOAD_COLS:
            if not _matches_download_filter(media, filter):
                return False
            continue
        # Virtual video field: the media has at least one known video
        if filter.filter_by in VIDEO_COLS:
            if _has_videos is None:
                _has_videos = bool(video_manager.read_for_media(media.id))
            if not _matches_boolean(_has_videos, filter):
                return False
            continue
        # Tags: a profile filter may read them (Tags Stage 2)
        if filter.filter_by in TAG_COLS:
            if _tag_ids is None:
                _tag_ids = tag_manager.read_ids_for_media(media.id)
            if not _matches_tags(_tag_ids, filter):
                return False
            continue
        # Handle special cases for 'has_file' and 'has_folder'
        if filter.filter_by in ("has_file", "has_folder"):
            if _files is None:
                _files = files_manager.read_by_media_id_flat(media.id)
            if not _matches_file_filter(_files, filter):
                return False
            continue
        # Generic attribute matching
        media_value = getattr(media, filter.filter_by, None)
        if not _matches_filter(media_value, filter):
            return False
    return True
