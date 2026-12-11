"""Status codes of the download, search and batch routes (#787 review)."""

from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
import pytest

from api.v1 import media as media_api
from exceptions import (
    FolderNotFoundError,
    ItemNotFoundError,
    ProfileSeasonError,
)
from api.v1.models import BatchUpdate


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [
        ItemNotFoundError("Media", 9),
        FolderNotFoundError("/gone"),
    ],
)
async def test_a_download_for_something_missing_is_a_404(error):
    with patch.object(
        media_api, "download_trailer_by_id", side_effect=error
    ):
        with pytest.raises(HTTPException) as caught:
            await media_api.download_media_trailer(9, 1)
    assert caught.value.status_code == 404


@pytest.mark.asyncio
async def test_a_search_for_an_unknown_media_item_is_a_404():
    with patch.object(
        media_api.media_manager,
        "read",
        side_effect=ItemNotFoundError("Media", 9),
    ):
        with pytest.raises(HTTPException) as caught:
            await media_api.search_for_trailer(9, 1)
    assert caught.value.status_code == 404


@pytest.mark.asyncio
async def test_a_batch_with_a_per_season_profile_is_a_409():
    with (
        patch.object(
            media_api,
            "batch_download_trailers",
            side_effect=ProfileSeasonError("Use the page of the series."),
        ),
        patch.object(
            media_api.websockets.ws_manager, "broadcast", new=AsyncMock()
        ),
    ):
        with pytest.raises(HTTPException) as caught:
            await media_api.batch_update_media(
                BatchUpdate(action="download", media_ids=[1], profile_id=2)
            )
    assert caught.value.status_code == 409
