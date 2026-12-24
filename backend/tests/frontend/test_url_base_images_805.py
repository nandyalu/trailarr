"""Images served under URL_BASE when uvicorn runs with --root-path (#805)."""

from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import FastAPI, Request, WebSocket
from fastapi.testclient import TestClient

from config.settings import app_settings
from frontend import router as frontend_router
from frontend.router import setup_frontend

INDEX_HTML = (
    '<!doctype html><html><head><base href="/"><title>Trailarr</title>'
    "</head><body><app-root></app-root></body></html>"
)
JPEG = b"\xff\xd8\xff\xe0fake-jpeg"
IMAGE = "images/shows/posters/abc123.jpg"


@pytest.fixture
def frontend_dir(tmp_path: Path) -> Path:
    build_dir = tmp_path / "frontend-build" / "browser"
    # A URL base with more than one segment needs its parent folder.
    (build_dir / "media").mkdir(parents=True)
    (build_dir / "assets").mkdir(parents=True)
    (build_dir / "index.html").write_text(INDEX_HTML, encoding="utf-8")
    (build_dir / "assets" / "style.css").write_text("body{}", encoding="utf-8")
    return build_dir


@pytest.fixture
def images_dir() -> Path:
    d = Path(app_settings.app_data_dir, "web", "images", "shows", "posters")
    d.mkdir(parents=True, exist_ok=True)
    (d / "abc123.jpg").write_bytes(JPEG)
    return d


@pytest.fixture(autouse=True)
def clear_sub_index_cache():
    frontend_router._sub_index_cache.clear()
    yield
    frontend_router._sub_index_cache.clear()


class UvicornRootPath:
    """Mimic `uvicorn --root-path X`, which prepends X to the request path."""

    def __init__(self, app, root_path: str) -> None:
        self.app = app
        self.root_path = root_path

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket") and self.root_path:
            scope = dict(scope)
            scope["path"] = self.root_path + scope.get("path", "")
            raw = scope.get("raw_path")
            if raw is not None:
                scope["raw_path"] = self.root_path.encode("latin-1") + raw
        await self.app(scope, receive, send)


def _build_app(frontend_dir: Path) -> FastAPI:
    app = FastAPI(
        docs_url=None, redoc_url=None, openapi_url="/api/v1/openapi.json"
    )

    @app.get("/status")
    async def status() -> dict:
        return {"status": "healthy"}

    @app.get("/api/v1/ping")
    async def ping() -> dict:
        return {"ping": "pong"}

    @app.get("/api/v1/root-path")
    async def api_root_path(request: Request) -> dict:
        return {"root_path": request.scope.get("root_path", "")}

    @app.get("/api/v1/docs")
    async def docs() -> dict:
        return {"docs": "ok"}

    @app.websocket("/ws/{client_id}")
    async def ws(websocket: WebSocket, client_id: int) -> None:
        await websocket.accept()
        await websocket.send_text(f"hello {client_id}")
        await websocket.close()

    with patch(
        "frontend.router._resolve_frontend_dir", return_value=frontend_dir
    ):
        setup_frontend(app)
    return app


def _client(frontend_dir: Path, url_base: str, root_path: str, monkeypatch):
    if url_base:
        monkeypatch.setenv("URL_BASE", url_base)
    else:
        monkeypatch.delenv("URL_BASE", raising=False)
    app = _build_app(frontend_dir)
    if root_path:
        # TestClient(root_path=...) sets scope["root_path"]; UvicornRootPath
        # adds the prepend that uvicorn --root-path does to the path.
        app = UvicornRootPath(app, root_path)
        return TestClient(app, root_path=root_path)
    return TestClient(app)


def _base_href(html: str) -> str:
    start = html.index('<base href="') + len('<base href="')
    return html[start : html.index('"', start)]


class TestImagesWithRootPath:
    """Docker starts uvicorn with --root-path $URL_BASE (scripts/start.sh)."""

    @pytest.fixture(params=["/trailarr", "/media/trailarr"])
    def url_base(self, request) -> str:
        return request.param

    @pytest.fixture
    def client(self, frontend_dir, images_dir, monkeypatch, url_base):
        return _client(frontend_dir, url_base, url_base, monkeypatch)

    def test_image_is_served(self, client, url_base):
        # uvicorn prepends the root path, so a browser request for
        # {url_base}/images/... arrives as {url_base}{url_base}/images/...
        for path in [
            f"/{IMAGE}",
            f"{url_base}/{IMAGE}",
            f"{url_base}{url_base}/{IMAGE}",
        ]:
            response = client.get(path)
            assert response.status_code == 200, path
            assert response.content == JPEG

    def test_api_status_docs_and_openapi_still_work(self, client, url_base):
        for prefix in ["", url_base, url_base + url_base]:
            assert client.get(f"{prefix}/status").status_code == 200
            response = client.get(f"{prefix}/api/v1/ping")
            assert response.status_code == 200, prefix
            assert response.json() == {"ping": "pong"}
            assert client.get(f"{prefix}/api/v1/docs").status_code == 200
            response = client.get(f"{prefix}/api/v1/openapi.json")
            assert response.status_code == 200, prefix
            assert "paths" in response.json()

    def test_root_path_is_kept_for_api_requests(self, client, url_base):
        # Only image requests lose the root path, so API responses that
        # depend on it (for example the OpenAPI servers list) stay the same.
        for prefix in ["", url_base, url_base + url_base]:
            response = client.get(f"{prefix}/api/v1/root-path")
            assert response.status_code == 200, prefix
            assert response.json() == {"root_path": url_base}

    def test_websocket_still_connects(self, client, url_base):
        for prefix in ["", url_base, url_base + url_base]:
            with client.websocket_connect(f"{prefix}/ws/1") as ws:
                assert ws.receive_text() == "hello 1"

    def test_index_and_deep_links_still_work(self, client, url_base):
        response = client.get(f"{url_base}/")
        assert response.status_code == 200
        assert _base_href(response.text) == f"{url_base}/"
        response = client.get(f"{url_base}/settings/general")
        assert response.status_code == 200
        assert _base_href(response.text) == f"{url_base}/"


class TestImagesWithoutRootPath:
    """Control: URL_BASE set, but the server adds no root path."""

    @pytest.fixture
    def client(self, frontend_dir, images_dir, monkeypatch):
        return _client(frontend_dir, "/trailarr", "", monkeypatch)

    @pytest.mark.parametrize("path", [f"/{IMAGE}", f"/trailarr/{IMAGE}"])
    def test_image_is_served(self, client, path):
        response = client.get(path)
        assert response.status_code == 200
        assert response.content == JPEG

    def test_api_and_status_still_work(self, client):
        assert client.get("/trailarr/api/v1/ping").status_code == 200
        assert client.get("/api/v1/ping").status_code == 200
        assert client.get("/trailarr/status").status_code == 200


class TestImagesWithoutUrlBase:
    """Control: no URL_BASE at all."""

    def test_image_is_served(self, frontend_dir, images_dir, monkeypatch):
        client = _client(frontend_dir, "", "", monkeypatch)
        response = client.get(f"/{IMAGE}")
        assert response.status_code == 200
        assert response.content == JPEG
        assert client.get("/api/v1/ping").status_code == 200
