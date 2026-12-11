"""Profile export and import (Phase 10, decision 8).

An export is a JSON object with a format number, the version of Trailarr
that wrote it, and the profile: its settings and its filter, with no ids.
A tag filter stores the id of a tag, and an id means nothing in another
Trailarr, so the export writes the tag name, and the import finds the tag
by name or creates it.
"""

from typing import Any

from pydantic import BaseModel, ValidationError

from app_logger import ModuleLogger
from config.settings import app_settings
import database.manager.tag as tag_manager
import database.manager.trailerprofile as trailerprofile_manager
from database.models.customfilter import CustomFilterCreate, FilterType
from database.models.filter import TAG_COLS, FilterCreate
from database.models.tag import TagCreate, normalize_tag_name, tag_name_key
from database.models.trailerprofile import (
    TrailerProfile,
    TrailerProfileCreate,
    TrailerProfileRead,
)
from exceptions import ItemExistsError, ItemNotFoundError, ProfileImportError

logger = ModuleLogger("ProfileTransfer")

# The format of an export. An import refuses a format it does not know, so
# a later change of the layout raises this number.
EXPORT_FORMAT = 1

# The settings that an export carries: every field of a new profile but
# the ids, the filter (written on its own) and the review mark of the
# v0.15.0 upgrade, which is a state of one Trailarr.
SETTINGS: list[str] = [
    name
    for name in TrailerProfileCreate.model_fields
    if name not in {"id", "customfilter_id", "customfilter", "needs_review"}
]


class ProfileImportResult(BaseModel):
    """What an import created."""

    profile: TrailerProfileRead
    created_tags: list[str] = []
    ignored_fields: list[str] = []
    app_version: str = ""


def export_profile(profile_id: int) -> dict[str, Any]:
    """Write a profile as an export object.

    Args:
        profile_id (int): The id of the profile.

    Returns:
        dict[str, Any]: The export, ready for JSON.

    Raises:
        ItemNotFoundError: If no profile has this id.
    """
    profile = trailerprofile_manager.get_trailerprofile(profile_id)
    settings = profile.model_dump(mode="json", include=set(SETTINGS))
    filters = []
    for row in profile.customfilter.filters:
        value = row.filter_value
        if row.filter_by in TAG_COLS:
            # Only a tag that the filter names travels, by its name. An
            # empty test ignores the value, so a stale id goes nowhere.
            value = (
                _tag_name(value)
                if _names_a_tag(row.filter_condition.value, value)
                else ""
            )
        filters.append(
            {
                "filter_by": row.filter_by,
                "filter_condition": row.filter_condition.value,
                "filter_value": value,
            }
        )
    return {
        "format": EXPORT_FORMAT,
        "app_version": app_settings.version,
        "profile": {
            **settings,
            "customfilter": {
                "filter_name": profile.customfilter.filter_name,
                "filters": filters,
            },
        },
    }


_TAG_CONDITIONS = ("CONTAINS", "NOT_CONTAINS")


def _names_a_tag(condition: Any, value: Any) -> bool:
    """True when a tags filter names one tag: `CONTAINS` or
    `NOT_CONTAINS` with a value. `IS_EMPTY` and `IS_NOT_EMPTY` name none,
    and their value means nothing (#787 review)."""
    return condition in _TAG_CONDITIONS and bool(value)


def _tag_name(tag_id: str) -> str:
    """The name of a tag, or an empty value for a tag that was deleted.

    A deleted tag has no name to write. The import refuses such a filter
    and says why, because a guess could make the profile match more.
    """
    try:
        return tag_manager.read(int(tag_id)).name
    except (ValueError, ItemNotFoundError):
        return ""


def import_profile(data: Any) -> ProfileImportResult:
    """Create a profile from an export object.

    The whole export is checked before anything is written, so a file
    that is not valid creates no profile and no tag.

    Args:
        data (Any): The parsed JSON of an export.

    Returns:
        ProfileImportResult: The new profile, the tags the import created,
            and the fields it did not know.

    Raises:
        ProfileImportError: If the data is not an export that this version
            of Trailarr can read.
    """
    if not isinstance(data, dict) or "profile" not in data:
        raise ProfileImportError(
            "This is not a profile export of Trailarr. An export has the"
            " keys 'format' and 'profile'."
        )
    # `True == 1` in Python, so a format of `true` must not pass.
    if isinstance(data.get("format"), bool) or (
        data.get("format") != EXPORT_FORMAT
    ):
        raise ProfileImportError(
            f"Trailarr cannot read a profile export of format"
            f" {data.get('format')!r}. This version reads format"
            f" {EXPORT_FORMAT}. Update Trailarr, then import the file again."
        )
    body = data["profile"]
    customfilter = body.get("customfilter") if isinstance(body, dict) else None
    if not isinstance(customfilter, dict):
        raise ProfileImportError(
            "The export has no profile filter ('profile.customfilter')."
        )
    ignored = sorted(set(body) - set(SETTINGS) - {"customfilter"})
    settings = {name: body[name] for name in SETTINGS if name in body}
    rows = customfilter.get("filters") or []
    if not isinstance(rows, list) or not all(
        isinstance(row, dict) for row in rows
    ):
        raise ProfileImportError("The filters of the export are not a list.")
    # Only the three fields of a filter come in. An id from the other
    # Trailarr would collide with a filter here.
    rows = [
        {
            "filter_by": (
                row["filter_by"].strip()
                if isinstance(row.get("filter_by"), str)
                else row.get("filter_by")
            ),
            "filter_condition": row.get("filter_condition"),
            "filter_value": row.get("filter_value"),
        }
        for row in rows
    ]

    for row in rows:
        if (
            row.get("filter_by") in TAG_COLS
            and row.get("filter_condition") in ("CONTAINS", "NOT_CONTAINS")
            and not row.get("filter_value")
        ):
            raise ProfileImportError(
                "A tags filter in the export names no tag, because the tag"
                " was deleted before the export. Remove that filter from the"
                " file, or write a tag name in it, and import it again."
            )

    def build(
        tag_ids: dict[str, int], *, dry_run: bool = False
    ) -> TrailerProfileCreate:
        filters = []
        for row in rows:
            row = dict(row)
            if row.get("filter_by") in TAG_COLS:
                if not _names_a_tag(
                    row.get("filter_condition"), row.get("filter_value")
                ):
                    row["filter_value"] = ""
                elif dry_run:
                    # Before the tags exist, any valid id lets the rest
                    # of the filter be checked.
                    row["filter_value"] = "1"
                else:
                    key = tag_name_key(normalize_tag_name(row["filter_value"]))
                    if key not in tag_ids:
                        # The tag was deleted while the import ran.
                        raise ProfileImportError(
                            f"The tag '{row['filter_value']}' is gone."
                            " Import the profile again."
                        )
                    row["filter_value"] = str(tag_ids[key])
            filters.append(FilterCreate.model_validate(row))
        create = TrailerProfileCreate(
            customfilter=CustomFilterCreate(
                filter_type=FilterType.TRAILER,
                filter_name=customfilter.get("filter_name") or "",
                filters=filters,
            ),
            **settings,
        )
        # The rules between settings are on the table model.
        TrailerProfile.model_validate(create)
        return create

    try:
        tag_names = [
            normalize_tag_name(row["filter_value"])
            for row in rows
            if row.get("filter_by") in TAG_COLS
            and _names_a_tag(
                row.get("filter_condition"), row.get("filter_value")
            )
        ]
        build({}, dry_run=True)
    except (ValidationError, ValueError) as e:
        raise ProfileImportError(
            f"The export has a setting that is not valid: {e}"
        ) from e
    if not (customfilter.get("filter_name") or "").strip():
        raise ProfileImportError("The profile in the export has no name.")

    tag_ids: dict[str, int] = {}
    created_tags: list[str] = []
    try:
        _find_or_create_tags(tag_names, tag_ids, created_tags)
        profile = trailerprofile_manager.create_trailerprofile(build(tag_ids))
    except Exception:
        # No profile, so the tags that the import created have no use.
        _remove_created_tags(created_tags, tag_ids)
        raise
    logger.info(
        f"Trailarr imported the profile '{profile.customfilter.filter_name}'."
        + (
            f" It created the tags: {', '.join(created_tags)}."
            if created_tags
            else ""
        )
    )
    return ProfileImportResult(
        profile=profile,
        created_tags=created_tags,
        ignored_fields=ignored,
        app_version=str(data.get("app_version") or ""),
    )


def _remove_created_tags(names: list[str], tag_ids: dict[str, int]) -> None:
    """Delete the tags that a failed import created."""
    for name in names:
        tag_id = tag_ids.get(tag_name_key(name))
        if tag_id is None:
            continue
        try:
            tag_manager.delete_tag(tag_id)
        except Exception as e:
            logger.warning(
                f"Trailarr could not remove the tag '{name}' after the"
                f" import failed: {e}"
            )


def _find_or_create_tags(
    names: list[str], existing: dict[str, int], created: list[str]
) -> None:
    """Find or create the tags with these names.

    The caller gives the two results, so it can remove the tags that a
    failed import created, also when the failure is in this function.

    Args:
        names (list[str]): The tag names.
        existing (dict[str, int]): Gets the tag ids by name key.
        created (list[str]): Gets the names of the tags that it created.
    """
    existing.update(
        {tag_name_key(tag.name): tag.id for tag in tag_manager.read_all()}
    )
    for name in dict.fromkeys(names):
        key = tag_name_key(name)
        if key in existing:
            continue
        try:
            existing[key] = tag_manager.create(TagCreate(name=name)).id
            created.append(name)
        except ItemExistsError:
            # Another request created it in the meantime.
            existing.update(
                {tag_name_key(t.name): t.id for t in tag_manager.read_all()}
            )
