"""Check whether a newer Trailarr image is published."""

import re

import aiohttp

from app_logger import ModuleLogger
from config.settings import app_settings

logger = ModuleLogger("UpdateChecker")


async def get_latest_image_version(image_name: str) -> str | None:
    """Gets the latest release tag from Github API asynchronously.
    Args:
        image_name (str): The name of the Docker image on Docker Hub. \n
            Example: "library/ubuntu" \n
    Returns:
        str|None: The latest release tag of the image.\n
            Example: "v0.2.0"
    """
    url = f"https://api.github.com/repos/{image_name}/releases/latest"
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url) as response:
                response.raise_for_status()
                release_data = await response.json()
                return release_data["tag_name"]
    except Exception as e:
        logger.error(
            f"Trailarr could not read the release information from GitHub:"
            f" {e}"
        )
        return None


def get_current_image_version(check_app: bool = True) -> str:
    """Gets the current version of the image running in the container."""
    if check_app:
        return app_settings.version
    return app_settings.ytdlp_version


def _version_tuple(version: str) -> tuple[int, ...] | None:
    """The numbers of a version such as "v0.14.5" or "2026.12.06".

    Returns:
        tuple[int, ...] | None: The numbers, or None when the version has
            other text, such as "0.6.0-beta" or a nightly build name.
    """
    match = re.fullmatch(r"v?(\d+(?:\.\d+)*)", version.strip())
    if not match:
        return None
    return tuple(int(part) for part in match.group(1).split("."))


def is_newer(latest: str, current: str) -> bool:
    """Whether the latest release is newer than the running version.

    A build that is newer than the latest release (a dev build before its
    release) must not report an update. When a version has text that is
    not a number, Trailarr cannot order the two, and any difference counts
    as an update, as before.
    """
    latest_parts = _version_tuple(latest)
    current_parts = _version_tuple(current)
    if latest_parts is None or current_parts is None:
        return latest != current
    return latest_parts > current_parts


async def check_for_update(check_app: bool = True) -> None:
    """Check for updates to the Docker image and yt-dlp version.
    Args:
        check_app (bool): If True, checks the app version, \
            otherwise checks yt-dlp version.
    Returns:
        None
    """
    if check_app:
        image_name = "nandyalu/trailarr"
    else:
        image_name = (
            "yt-dlp/yt-dlp-nightly-builds"
            if app_settings.ytdlp_nightly
            else "yt-dlp/yt-dlp"
        )
    _app = "Trailarr" if check_app else "yt-dlp"
    current_version = get_current_image_version(check_app)
    logger.info(f"The current version of {_app} is {current_version}.")
    latest_version = await get_latest_image_version(image_name)

    if not latest_version:
        return

    if is_newer(latest_version, current_version):
        logger.info(
            f"A newer version of {_app} is available: {latest_version}."
            " Update when you can."
        )
        if check_app:
            app_settings.update_available = True
        else:
            app_settings.update_available_ytdlp = True
    else:
        logger.info(f"{_app} is up to date at version {current_version}.")


async def check_for_updates():
    """Check for updates to the Docker image and yt-dlp version."""
    await check_for_update(True)  # Check app version
    await check_for_update(False)  # Check yt-dlp version


# if __name__ == "__main__":
#     asyncio.run(check_for_updates())
