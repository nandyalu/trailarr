"""Image downloads use the proxy from the environment, but not for Plex."""

import asyncio
from io import BytesIO

import pytest
from PIL import Image

from services.images.image import download_image


async def _start_proxy(requests: list[str]) -> asyncio.Server:
    """Start a proxy that records each request line and returns a JPEG."""
    buffer = BytesIO()
    Image.new("RGB", (2, 2)).save(buffer, format="JPEG")
    body = buffer.getvalue()

    async def handle(
        reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        head = await reader.readuntil(b"\r\n\r\n")
        requests.append(head.decode().splitlines()[0])
        writer.write(
            b"HTTP/1.1 200 OK\r\nContent-Type: image/jpeg\r\n"
            b"Connection: close\r\n"
            b"Content-Length: %d\r\n\r\n" % len(body) + body
        )
        await writer.drain()
        writer.close()

    return await asyncio.start_server(handle, "127.0.0.1", 0)


@pytest.mark.parametrize(
    "headers, expected",
    [
        (None, "GET http://127.0.0.1:{port}/a.jpg HTTP/1.1"),
        ({"X-Plex-Token": "secret"}, "GET /a.jpg HTTP/1.1"),
    ],
)
@pytest.mark.asyncio
async def test_only_images_without_headers_use_the_proxy(
    monkeypatch: pytest.MonkeyPatch, headers: dict | None, expected: str
) -> None:
    requests: list[str] = []
    server = await _start_proxy(requests)
    port = server.sockets[0].getsockname()[1]
    for name in ("no_proxy", "NO_PROXY", "HTTP_PROXY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("http_proxy", f"http://127.0.0.1:{port}")
    async with server:
        # The server is both the proxy and the origin. A proxied request has
        # the full URL in its request line, and a direct one has the path.
        await download_image(f"http://127.0.0.1:{port}/a.jpg", headers)
    assert requests == [expected.format(port=port)]
