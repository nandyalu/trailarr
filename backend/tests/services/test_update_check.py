"""The update check compares versions as numbers (hygiene H28).

A dev build is newer than the latest release, and `!=` reported that as an
update.
"""

import pytest

from services.updates.docker_check import is_newer


@pytest.mark.parametrize(
    ("latest", "current", "expected"),
    [
        ("v0.14.5", "v0.14.5", False),
        ("v0.14.5", "0.14.5", False),
        ("v0.14.5", "v0.15.0", False),
        ("v0.15.0", "v0.14.5", True),
        ("v0.14.10", "v0.14.9", True),
        ("2026.12.06", "2026.11.23", True),
        ("2026.12.06", "2026.12.06.232415", False),
        ("2026.12.06.232415", "2026.12.06", True),
    ],
)
def test_numeric_versions(latest, current, expected):
    assert is_newer(latest, current) is expected


def test_a_version_with_text_falls_back_to_any_difference():
    assert is_newer("v0.14.5", "2612071234-nightly") is True
    assert is_newer("v0.6.0-beta", "v0.6.0-beta") is False


@pytest.mark.parametrize(
    "latest, current, expected",
    [
        # #787 review: a release candidate ahead of the stable release.
        ("v0.14.5", "v0.15.0-rc1", False),
        ("v0.15.0", "v0.15.0-rc1", True),
        ("v0.15.0-rc2", "v0.15.0-rc1", True),
        ("v0.15.0-beta", "v0.15.0-rc1", False),
        # Versions of unequal length.
        ("v0.15.0", "v0.15", False),
        ("v0.15.1", "v0.15", True),
        # yt-dlp writes a zero before a one-digit month or day.
        ("2026.12.06", "2026.12.6", False),
    ],
)
def test_pre_releases_and_lengths(latest, current, expected):
    assert is_newer(latest, current) is expected


def test_the_fallback_ignores_spaces_and_the_v():
    assert is_newer(" v0.6.0-x ", "0.6.0-x") is False
