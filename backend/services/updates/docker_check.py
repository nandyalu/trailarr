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
        async with aiohttp.ClientSession(trust_env=True) as session:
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


# The order of pre-release tags. A final release comes after all of them.
_PRE_RELEASE_RANK = {"dev": 0, "a": 1, "alpha": 1, "b": 2, "beta": 2}
_PRE_RELEASE_RANK.update({"rc": 3, "pre": 3})


def _version_key(
    version: str,
) -> tuple[tuple[int, ...], tuple[int, int]] | None:
    """The parts of a version such as "v0.14.5", "2026.12.06" or
    "v0.15.0-rc1", for an order.

    Returns:
        tuple | None: The numbers, and the pre-release rank and number. A
            final release has the rank after every pre-release. None when
            the version has other text, such as a nightly build name.
    """
    match = re.fullmatch(
        r"v?(\d+(?:\.\d+)*)(?:[-.]?([a-z]+)[.-]?(\d*))?",
        version.strip().lower(),
    )
    if not match:
        return None
    numbers = tuple(int(part) for part in match.group(1).split("."))
    tag = match.group(2)
    if tag is None:
        return numbers, (len(_PRE_RELEASE_RANK), 0)
    if tag not in _PRE_RELEASE_RANK:
        return None
    return numbers, (_PRE_RELEASE_RANK[tag], int(match.group(3) or 0))


def is_newer(latest: str, current: str) -> bool:
    """Whether the latest release is newer than the running version.

    A build that is newer than the latest release (a dev build or a
    release candidate before its release) must not report an update.
    `v0.15` and `v0.15.0` are the same version. When a version has text
    that Trailarr cannot order, any difference counts as an update.
    """
    latest_key = _version_key(latest)
    current_key = _version_key(current)
    if latest_key is None or current_key is None:
        return latest.strip().lstrip("vV") != current.strip().lstrip("vV")
    (latest_numbers, latest_pre), (current_numbers, current_pre) = (
        latest_key,
        current_key,
    )
    # Pad with zeros, so that 0.15 and 0.15.0 compare equal.
    width = max(len(latest_numbers), len(current_numbers))
    latest_numbers += (0,) * (width - len(latest_numbers))
    current_numbers += (0,) * (width - len(current_numbers))
    return (latest_numbers, latest_pre) > (current_numbers, current_pre)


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
