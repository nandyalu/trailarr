"""Download and store the poster and the fanart of a media item.

Images are stored under the config folder, named by a hash of the source
URL, so the same image is downloaded once. The media row keeps the path
that the web UI asks for.
"""

import asyncio
from functools import lru_cache
import hashlib
from io import BytesIO
from pathlib import Path
import threading
import aiohttp
import aiofiles.os
from PIL import Image

from app_logger import ModuleLogger
from config.settings import app_settings
from database.models.helpers import MediaImage
from database.manager import media as media_manager

logger = ModuleLogger("Images")

POSTER = (300, 450)
FANART = (1280, 720)
IMAGES_PATH = Path(app_settings.app_data_dir, "web", "images")
STATIC_PATH_MOVIES = IMAGES_PATH / "movies"
STATIC_PATH_SHOWS = IMAGES_PATH / "shows"

_IMAGES_URL_PREFIX = "/images"


def _url_to_fs_path(url_path: str) -> Path:
    """Convert a /images/... URL path back to the filesystem path.
    Also handles legacy absolute filesystem paths stored by older versions."""
    rel = url_path.removeprefix(_IMAGES_URL_PREFIX + "/")
    return IMAGES_PATH / rel


@lru_cache
def get_base_path(is_movie: bool, is_poster: bool) -> Path:
    """Get the base path for saving images, and create it once. \n
    The cache is synchronous on purpose. The scheduler runs each job on its
    own event loop, and an async cache clears itself on every loop change
    and warns about it. The folder only has to exist once per process. \n
    Args:
        is_movie (bool): Whether the media type is movie or show.
        is_poster (bool): Whether the image is a poster or fanart."""
    base_path = STATIC_PATH_MOVIES if is_movie else STATIC_PATH_SHOWS
    base_path = base_path / "posters" if is_poster else base_path / "fanart"
    try:
        base_path.mkdir(parents=True, exist_ok=True)
    except OSError:
        logger.error(
            f"Trailarr could not create the images folder '{base_path}'."
        )
    return base_path


def get_md5_filename(url: str) -> str:
    """Get the MD5 hash of the image URL. \n
    Args:
        url (str): URL of the image."""
    # Return the MD5 hash of the URL as the filename (str)
    return hashlib.md5(url.encode(), usedforsecurity=False).hexdigest()


async def delete_image(image_path: str):
    """Delete an image from disk. \n
    Args:
        image_path (str): Path to the image."""
    try:
        if await aiofiles.os.path.exists(image_path):
            await aiofiles.os.remove(image_path)
        else:
            logger.debug(f"Image not found: '{image_path}'")
    except Exception:
        logger.error(f"Trailarr could not delete the image '{image_path}'.")
    return


async def download_needed(is_movie: bool, media: MediaImage) -> bool:
    """Check if a poster or fanart needs to be downloaded. \n
    If image URL updated, deletes old image and sets new path. \n
    This modifies the `media` object's `image_path` if needed. \n
    Args:
        is_movie (bool): Whether the media type is movie or show.
        media (MediaImage): Media image object."""
    if not media.image_url:
        return False
    base_path = get_base_path(is_movie, media.is_poster)
    filename = get_md5_filename(media.image_url)
    file_path = base_path / f"{filename}.jpg"
    # Check if a poster/artwork already exists
    url_path = (
        _IMAGES_URL_PREFIX
        + "/"
        + file_path.relative_to(IMAGES_PATH).as_posix()
    )
    if media.image_path:
        # Check if the existing path matches with new path
        if media.image_path != url_path:
            logger.debug(
                f"The image for this media item changed. Trailarr deletes"
                f" the old file '{media.image_path}'.",
                **logger.media(media.id),
            )
            await delete_image(str(_url_to_fs_path(media.image_path)))
    # Update the image path
    media.image_path = url_path
    # Check if the file exists
    if await aiofiles.os.path.exists(file_path):
        return False  # Poster/Artwork already exist
    return True


async def download_image(url: str, headers: dict | None = None) -> Image.Image:
    """Download an image from a URL. \n
    Args:
        url (str): URL of the image.
        headers (dict | None): Optional extra HTTP headers (e.g. X-Plex-Token).
    """
    # Only Plex images have headers. The Plex server is usually on the local
    # network, so do not send the request and its token through the proxy.
    use_proxy_env = not headers
    async with aiohttp.ClientSession(trust_env=use_proxy_env) as session:
        async with session.get(url, headers=headers) as response:
            response.raise_for_status()
            image_data = await response.read()
            image_file = BytesIO(image_data)
            image = Image.open(image_file)
            return image.convert("RGB")  # Convert to RGB for consistency


# ? Is the return value needed here?
async def process_image(
    is_movie: bool, media: MediaImage, retries: int = 3
) -> bool:
    """Process a media image, download it if updated/doesn't exist, and save it to disk. \n
    Args:
        is_movie (bool): Whether the media type is movie or show.
        media (MediaImage): Media image object.
        retries (int) [Optional]: Number of retries in case of failure. Default is 3.
    """
    # keep original path for update check
    _image_path = media.image_path
    if not await download_needed(is_movie, media):
        return _image_path != media.image_path
    # download_needed() checks if image_url is None and returns False,
    # and sets image_path if empty/updated.
    # We are checking them here to make sure nothing went wrong, also for type checking.
    if media.image_url is None or media.image_path is None:
        return _image_path != media.image_path
    # Set the image type
    image_dimensions = POSTER if media.is_poster else FANART
    # Download image from URL and save it to disk
    try:
        image = await download_image(media.image_url, headers=media.headers)
        image.thumbnail(image_dimensions)
        image.save(
            _url_to_fs_path(media.image_path),
            format="JPEG",
            optimize=True,
            progressive=True,
        )
        logger.debug(
            f"Trailarr downloaded an image from '{media.image_url}' to"
            f" '{media.image_path}'.",
            **logger.media(media.id),
        )
    except Exception:
        if retries > 0:
            return await process_image(is_movie, media, retries - 1)
        else:
            logger.debug(
                f"Trailarr could not download an image from"
                f" '{media.image_url}'.",
                **logger.media(media.id),
            )
            return False
    return True


async def refresh_media_images(
    is_movie: bool,
    media_list: list[MediaImage],
    stop_event: threading.Event | None = None,
) -> None:
    """Refresh images in the disk. \n
    New images will be downloaded if:
    - The image URL is updated.
    - The image doesn't exist in the disk.
    - The existing image path doesn't match with md5 hash of URL. \n
    If an image with the same URL already exists, image path will be set to existing image. \n
    Note: \n
        The `media_list` objects will be modified in place. \n
        Also updates the database with new image paths. \n
    Args:
        is_movie (bool): Whether the media type is movie or show.
        media_list (list[MediaImage]): List of media image objects.
        stop_event (threading.Event Optional=None): Event to signal stopping the operation. \n
    Returns:
        None
    """

    sem = asyncio.Semaphore(5)  # Limit to 5 concurrent downloads

    async def download(media_image: MediaImage):
        if stop_event and stop_event.is_set():
            logger.info(
                "Trailarr stopped the image refresh. A stop was requested."
            )
            return
        async with sem:  # Wait for a free slot in the semaphore
            updated = await process_image(is_movie, media_image)
            if updated:
                media_manager.update_media_image(media_image)
            return

    # Start all downloads and wait for them to complete
    await asyncio.gather(*(download(media) for media in media_list))
    return
