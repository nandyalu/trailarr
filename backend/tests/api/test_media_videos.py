"""API tests for adding and deleting known videos on a media item.

Covers two bugs reported together:
1. `_read_youtube_id` only checked `len(yt_id) < 11` for non-`http` inputs, so
   pasting an entire `yt-dlp ... https://www.youtube.com/watch?v=...` command
   was accepted and saved verbatim as `video_id`.
2. `DELETE /api/v1/media/{media_id}/videos/{video_id}` could not remove any
   stored `video_id` containing slashes or `?` because the request missed the
   route and hit the GET-only SPA catch-all (405 Method Not Allowed). Passing
   `video_id` as a query parameter on `DELETE /api/v1/media/{media_id}/videos`
   removes even malformed legacy entries safely.
"""

from urllib.parse import urlencode
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI, HTTPException

from api.v1.media import _read_youtube_id, media_router

YTDLP_COMMAND = (
    'yt-dlp -f "bestvideo+bestaudio/best" -o "input.%(ext)s"'
    " --no-warnings https://www.youtube.com/watch?v=gCBDaA3eo18"
)


def _app_with_spa_fallback() -> FastAPI:
    """Mount `media_router` plus a GET-only SPA catch-all, mirroring main.py."""
    app = FastAPI()
    app.include_router(media_router, prefix="/api/v1")

    @app.get("/{full_path:path}")
    async def spa_fallback(full_path: str) -> dict[str, str]:
        return {"path": full_path}

    return app


async def _asgi_request(
    app: FastAPI,
    method: str,
    path: str,
    *,
    query: dict[str, str] | None = None,
    raw_query: bytes | None = None,
) -> int:
    """Send one ASGI HTTP request directly through FastAPI's router."""
    query_bytes = (
        raw_query
        if raw_query is not None
        else urlencode(query or {}).encode("ascii")
    )
    status_code = 0

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        nonlocal status_code
        if message["type"] == "http.response.start":
            status_code = message["status"]

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("utf-8"),
        "query_string": query_bytes,
        "headers": [],
        "server": ("testserver", 80),
        "client": ("127.0.0.1", 12345),
    }
    await app(scope, receive, send)
    return status_code


class TestReadYoutubeId:

    @pytest.mark.parametrize(
        "raw,expected",
        [
            ("gCBDaA3eo18", "gCBDaA3eo18"),
            ("  gCBDaA3eo18  ", "gCBDaA3eo18"),
            ("eN_8Pl0gexo", "eN_8Pl0gexo"),
            ("https://www.youtube.com/watch?v=gCBDaA3eo18", "gCBDaA3eo18"),
            ("http://www.youtube.com/watch?v=gCBDaA3eo18", "gCBDaA3eo18"),
            ("https://youtu.be/gCBDaA3eo18?si=abc123", "gCBDaA3eo18"),
            ("https://www.youtube.com/shorts/gCBDaA3eo18", "gCBDaA3eo18"),
            ("https://www.youtube.com/live/gCBDaA3eo18", "gCBDaA3eo18"),
            ("www.youtube.com/watch?v=gCBDaA3eo18", "gCBDaA3eo18"),
            ("youtu.be/gCBDaA3eo18", "gCBDaA3eo18"),
        ],
    )
    def test_accepts_valid_youtube_ids_and_urls(self, raw, expected):
        assert _read_youtube_id(raw) == expected

    @pytest.mark.parametrize(
        "raw",
        [
            "",
            "   ",
            "short",
            "too_long_youtube_id",
            "abc/def/ghi",
            "abc?v=12345",
            "abc def ghi",
            "https://vimeo.com/123456789",
            "https://www.youtube.com/watch?v=short",
            YTDLP_COMMAND,
        ],
    )
    def test_rejects_invalid_values_with_406(self, raw):
        with pytest.raises(HTTPException) as exc_info:
            _read_youtube_id(raw)
        assert exc_info.value.status_code == 406


class TestMediaVideosEndpoints:

    @pytest.mark.asyncio
    async def test_post_rejects_ytdlp_command_with_406(self):
        app = _app_with_spa_fallback()
        with patch("api.v1.media.media_service.add_video") as mock_add:
            status_code = await _asgi_request(
                app,
                "POST",
                "/api/v1/media/42/videos",
                query={"yt_id": YTDLP_COMMAND},
            )
        assert status_code == 406
        mock_add.assert_not_called()

    @pytest.mark.asyncio
    async def test_delete_by_query_removes_malformed_video_id(self):
        """A legacy malformed video_id with spaces, quotes, +, /, //, %, and ?
        round-trips intact through DELETE /api/v1/media/{id}/videos?video_id=."""
        app = _app_with_spa_fallback()
        # Exact query string produced by Angular's HttpParams (encodeURI + [&+#])
        angular_query = (
            b"video_id=yt-dlp%20-f%20%22bestvideo%2Bbestaudio/best%22%20-o%20"
            b"%22input.%25(ext)s%22%20--no-warnings%20"
            b"https://www.youtube.com/watch?v=gCBDaA3eo18"
        )
        with (
            patch(
                "api.v1.media.media_service.remove_video",
                return_value=True,
            ) as mock_remove,
            patch(
                "api.v1.media.websockets.ws_manager.broadcast",
                new=AsyncMock(),
            ),
        ):
            status_code = await _asgi_request(
                app,
                "DELETE",
                "/api/v1/media/42/videos",
                raw_query=angular_query,
            )
        assert status_code == 200
        mock_remove.assert_called_once_with(42, YTDLP_COMMAND, None)

    @pytest.mark.asyncio
    async def test_delete_by_query_returns_404_when_missing(self):
        app = _app_with_spa_fallback()
        with patch(
            "api.v1.media.media_service.remove_video",
            return_value=False,
        ) as mock_remove:
            status_code = await _asgi_request(
                app,
                "DELETE",
                "/api/v1/media/42/videos",
                query={"video_id": "gCBDaA3eo18"},
            )
        assert status_code == 404
        mock_remove.assert_called_once_with(42, "gCBDaA3eo18", None)

    @pytest.mark.asyncio
    async def test_delete_by_path_remains_supported_for_valid_ids(self):
        """Backward compatibility for callers using DELETE .../videos/{video_id}."""
        app = _app_with_spa_fallback()
        with (
            patch(
                "api.v1.media.media_service.remove_video",
                return_value=True,
            ) as mock_remove,
            patch(
                "api.v1.media.websockets.ws_manager.broadcast",
                new=AsyncMock(),
            ),
        ):
            status_code = await _asgi_request(
                app,
                "DELETE",
                "/api/v1/media/42/videos/gCBDaA3eo18",
            )
        assert status_code == 200
        mock_remove.assert_called_once_with(42, "gCBDaA3eo18", None)


class TestDeleteASeasonVideo:
    @pytest.mark.asyncio
    async def test_the_season_reaches_the_service(self):
        """#787 review: a video of one season can be removed."""
        app = _app_with_spa_fallback()
        with (
            patch(
                "api.v1.media.media_service.remove_video",
                return_value=True,
            ) as mock_remove,
            patch(
                "api.v1.media.websockets.ws_manager.broadcast",
                new=AsyncMock(),
            ),
        ):
            status_code = await _asgi_request(
                app,
                "DELETE",
                "/api/v1/media/42/videos",
                query={"video_id": "gCBDaA3eo18", "season": "2"},
            )
        assert status_code == 200
        mock_remove.assert_called_once_with(42, "gCBDaA3eo18", 2)
