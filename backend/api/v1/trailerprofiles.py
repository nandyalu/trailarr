"""Trailer profiles: what to download, and for which media."""

import functools
from typing import Any

from fastapi import APIRouter, Body, HTTPException

from api.v1.models import ErrorResponse, UpdateSetting
from app_logger import ModuleLogger
from exceptions import ItemNotFoundError
from database.manager import trailerprofile
from database.models.trailerprofile import (
    TrailerProfileCreate,
    TrailerProfileRead,
)

from services.profile_presets import PRESETS, ProfilePreset
from services.profile_transfer import (
    ProfileImportResult,
    export_profile,
    import_profile,
)

logger = ModuleLogger("TrailerProfileAPI")

trailerprofiles_router = APIRouter(
    prefix="/trailerprofiles", tags=["Trailer Profiles"]
)


@trailerprofiles_router.get(
    "/",
    response_model=list[TrailerProfileRead],
    summary="Get all trailer profiles",
    description="Get all trailer profiles",
)
async def get_trailer_profiles() -> list[TrailerProfileRead]:
    """
    Get all trailer profiles.

    Returns:
        list[TrailerProfileRead]: List of trailer profiles.
    """
    return trailerprofile.get_trailerprofiles()


# The errors that `handle_exceptions` gives, for the API docs.
_ERRORS: dict[int | str, dict[str, Any]] = {
    400: {"model": ErrorResponse, "description": "Invalid request"},
    404: {"model": ErrorResponse, "description": "Profile not found"},
}


def handle_exceptions(func):
    """
    Decorator to handle exceptions for trailer profile endpoints.
    Logs the exception and raises HTTPException with a cleaned-up message.
    """

    @functools.wraps(func)
    async def wrapper(*args, **kwargs):
        try:
            return await func(*args, **kwargs)
        except HTTPException:
            raise
        except ItemNotFoundError as e:
            logger.error(e)
            raise HTTPException(status_code=404, detail=str(e))
        except Exception as e:
            logger.error(e)
            # Try to extract a user-friendly message, fallback to str(e)
            try:
                _msg = str(e).split("Value error, ")[1].split(" [")[0].strip()
            except Exception:
                _msg = str(e)
            raise HTTPException(status_code=400, detail=_msg)

    return wrapper


@trailerprofiles_router.post(
    "/",
    response_model=TrailerProfileRead,
    summary="Create a new trailer profile",
    description="Create a new trailer profile",
    responses=_ERRORS,
)
@handle_exceptions
async def create_trailer_profile(
    trailerprofile_create: TrailerProfileCreate,
) -> TrailerProfileRead:
    """
    Create a new trailer profile.
    Args:
        trailerprofile_create (TrailerProfileCreate): Trailer profile data to create.
    Returns:
        TrailerProfileRead: Created trailer profile.
    """
    return trailerprofile.create_trailerprofile(trailerprofile_create)


@trailerprofiles_router.get(
    "/presets",
    response_model=list[ProfilePreset],
    summary="Get the profile presets",
    description="Get the built-in presets that a new profile can start from.",
)
async def get_profile_presets() -> list[ProfilePreset]:
    """The built-in profile presets (Phase 10)."""
    return PRESETS


@trailerprofiles_router.post(
    "/import",
    response_model=ProfileImportResult,
    summary="Import a trailer profile",
    description=(
        "Create a profile from a profile export. The response says which"
        " tags the import created and which fields it did not know."
    ),
    responses=_ERRORS,
)
@handle_exceptions
async def import_trailer_profile(
    # Any JSON: the import says why a list or a number is not an export.
    data: Any = Body(...),
) -> ProfileImportResult:
    """
    Import a trailer profile from an export.

    Args:
        data (Any): The parsed JSON of a profile export.

    Returns:
        ProfileImportResult: The new profile and what the import did.
    """
    return import_profile(data)


@trailerprofiles_router.get(
    "/{trailerprofile_id}/export",
    response_model=dict[str, Any],
    summary="Export a trailer profile",
    description=(
        "Get a profile as an export: its settings and its filter, with no"
        " ids and with tag names."
    ),
    responses=_ERRORS,
)
@handle_exceptions
async def export_trailer_profile(trailerprofile_id: int) -> dict[str, Any]:
    """
    Export a trailer profile.

    Args:
        trailerprofile_id (int): ID of the trailer profile.

    Returns:
        dict[str, Any]: The export.
    """
    return export_profile(trailerprofile_id)


@trailerprofiles_router.get(
    "/{trailerprofile_id}",
    response_model=TrailerProfileRead,
    summary="Get a trailer profile by ID",
    description="Get a trailer profile by ID",
    responses=_ERRORS,
)
@handle_exceptions
async def get_trailer_profile(
    trailerprofile_id: int,
) -> TrailerProfileRead:
    """
    Get a trailer profile by ID.

    Args:
        trailerprofile_id (int): ID of the trailer profile.

    Returns:
        TrailerProfileRead: Trailer profile.
    """
    return trailerprofile.get_trailerprofile(trailerprofile_id)


@trailerprofiles_router.put(
    "/{trailerprofile_id}",
    response_model=TrailerProfileRead,
    summary="Update a trailer profile",
    description="Update a trailer profile",
    responses=_ERRORS,
)
@handle_exceptions
async def update_trailer_profile(
    trailerprofile_id: int,
    trailerprofile_update: TrailerProfileCreate,
) -> TrailerProfileRead:
    """
    Update a trailer profile by ID.
    Args:
        trailerprofile_id (int): ID of the trailer profile.
        trailerprofile_create (TrailerProfileCreate): Trailer profile data to update.
    Returns:
        TrailerProfileRead: Updated trailer profile.
    """
    return trailerprofile.update_trailerprofile(
        trailerprofile_id, trailerprofile_update
    )


@trailerprofiles_router.post(
    "/{trailerprofile_id}/setting",
    response_model=TrailerProfileRead,
    summary="Update a trailer profile setting",
    description="Update a trailer profile setting",
    responses=_ERRORS,
)
@handle_exceptions
async def update_trailer_profile_setting(
    trailerprofile_id: int, update: UpdateSetting
) -> TrailerProfileRead:
    """
    Update a trailer profile setting by ID.
    Args:
        trailerprofile_id (int): ID of the trailer profile.
        update (UpdateSetting): UpdateSetting model containing the key and value to update.
    Returns:
        TrailerProfileRead: Updated trailer profile.
    """
    return trailerprofile.update_trailerprofile_setting(
        trailerprofile_id, update.key, update.value
    )


@trailerprofiles_router.delete(
    "/{trailerprofile_id}",
    response_model=bool,
    summary="Delete a trailer profile",
    description="Delete a trailer profile",
    responses=_ERRORS,
)
@handle_exceptions
async def delete_trailer_profile(
    trailerprofile_id: int,
) -> bool:
    """
    Delete a trailer profile by ID.
    Args:
        trailerprofile_id (int): ID of the trailer profile.
    Returns:
        bool: True if the trailer profile was deleted successfully. \
            Raises HTTPException otherwise.
    """
    return trailerprofile.delete_trailerprofile(trailerprofile_id)
