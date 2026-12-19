"""The Plex token goes only to the Plex server."""

import pytest

from tasks.image_refresh import _plex_headers

PLEX = "http://192.168.1.5:32400"


@pytest.mark.parametrize(
    "image_url, plex_url, has_token",
    [
        (f"{PLEX}/library/metadata/1/thumb/2", PLEX, True),
        (f"{PLEX}/library/metadata/1/thumb/2", f"{PLEX}/", True),
        (f"{PLEX}/library/metadata/1/thumb/2", "192.168.1.5:32400", True),
        ("https://image.tmdb.org/t/p/original/a.jpg", PLEX, False),
        (f"{PLEX}0/library/metadata/1/thumb/2", PLEX, False),
        (None, PLEX, False),
        ("https://image.tmdb.org/t/p/original/a.jpg", "", False),
    ],
)
def test_plex_headers(
    image_url: str | None, plex_url: str, has_token: bool
) -> None:
    expected = {"X-Plex-Token": "secret"} if has_token else None
    assert _plex_headers(image_url, plex_url, "secret") == expected
