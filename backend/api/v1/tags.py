"""Tags that the user puts on media items (#491).

Tags are user-owned state: only these endpoints and the `tag` and `untag`
actions of `POST /media/batch_update` change them.
"""

from fastapi import APIRouter, status

from api.v1 import errors, websockets
from api.v1.models import ErrorResponse
from app_logger import ModuleLogger
import database.manager.tag as tag_manager
from database.models.tag import TagCreate, TagRead

logger = ModuleLogger("TagsAPI")

tags_router = APIRouter(prefix="/tags", tags=["Tags"])

_NOT_FOUND = {
    status.HTTP_404_NOT_FOUND: {
        "model": ErrorResponse,
        "description": "Tag Not Found",
    }
}
_CONFLICT = {
    status.HTTP_409_CONFLICT: {
        "model": ErrorResponse,
        "description": "A tag with this name exists",
    }
}
_ERROR = {
    status.HTTP_500_INTERNAL_SERVER_ERROR: {
        "model": ErrorResponse,
        "description": "Unexpected error",
    }
}


@tags_router.get("/", responses=_ERROR)
async def get_tags() -> list[TagRead]:
    """Get every tag, by name. \n
    Returns:
        list[TagRead]: The tags, each with the number of media items that
            have it.
    """
    try:
        return tag_manager.read_all()
    except Exception as e:
        raise errors.as_http_error(e, logger=logger, action="Read the tags")


@tags_router.post(
    "/",
    status_code=status.HTTP_201_CREATED,
    responses={**_CONFLICT, **_ERROR},
)
async def create_tag(tag: TagCreate) -> TagRead:
    """Create a tag. \n
    Trailarr trims the name and changes each run of spaces to one space. A
    name is unique with no attention to case, so 'Reviewed' and 'reviewed'
    are one tag. \n
    Args:
        tag (TagCreate): The name of the tag, at most 50 characters. \n
    Returns:
        TagRead: The new tag.
    """
    try:
        created = tag_manager.create(tag)
    except Exception as e:
        raise errors.as_http_error(
            e,
            logger=logger,
            action="Create the tag",
            safe_status=status.HTTP_409_CONFLICT,
        )
    logger.info(f"Trailarr created the tag '{created.name}'.")
    await websockets.ws_manager.broadcast(
        f"Trailarr created the tag '{created.name}'.", "Success", reload="tags"
    )
    return created


@tags_router.put(
    "/{tag_id}",
    responses={**_NOT_FOUND, **_CONFLICT, **_ERROR},
)
async def rename_tag(tag_id: int, tag: TagCreate) -> TagRead:
    """Give a tag a new name. \n
    The media items keep the tag, and a view that filters on it keeps
    working. \n
    Args:
        tag_id (int): The id of the tag.
        tag (TagCreate): The new name. \n
    Returns:
        TagRead: The renamed tag.
    """
    try:
        renamed = tag_manager.rename(tag_id, tag)
    except Exception as e:
        raise errors.as_http_error(
            e,
            logger=logger,
            action="Rename the tag",
            safe_status=status.HTTP_409_CONFLICT,
        )
    logger.info(f"Trailarr renamed a tag to '{renamed.name}'.")
    await websockets.ws_manager.broadcast(
        f"Trailarr renamed the tag to '{renamed.name}'.",
        "Success",
        reload="tags",
    )
    return renamed


@tags_router.delete("/{tag_id}", responses={**_NOT_FOUND, **_ERROR})
async def delete_tag(tag_id: int) -> str:
    """Delete a tag, and take it off every media item. \n
    A view that filters on the tag then matches nothing. \n
    Args:
        tag_id (int): The id of the tag. \n
    Returns:
        str: A line that says what changed.
    """
    try:
        deleted = tag_manager.delete_tag(tag_id)
    except Exception as e:
        raise errors.as_http_error(e, logger=logger, action="Delete the tag")
    items = (
        "1 media item"
        if deleted.media_count == 1
        else f"{deleted.media_count} media items"
    )
    msg = f"Trailarr deleted the tag '{deleted.name}' and took it off {items}."
    logger.info(msg)
    await websockets.ws_manager.broadcast(msg, "Success", reload="tags,media")
    return msg
