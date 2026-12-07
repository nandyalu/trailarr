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
