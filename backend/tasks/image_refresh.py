"""Download the poster and the fanart of every media item.

Images come from the Arr server or from TMDB. The task stores them under
the config folder and records the path on the media row.
"""

import threading

import database.manager.media as media_manager
import database.manager.connection as connection_manager
from database.models.helpers import MediaImage
from services.images.image import refresh_media_images
from app_logger import ModuleLogger

logger = ModuleLogger("ImageRefreshTasks")


async def refresh_images(
    recent_only: bool = False, stop_event: threading.Event | None = None
):
    """Refresh images in the system, and update paths in database as \
        needed. This task should be run periodically to ensure that \
        images are up-to-date.
    """
    logger.info("Trailarr refreshes the images.")

    await refresh_and_save_media_images(
        is_movie=True, recent_only=recent_only, stop_event=stop_event
    )

    await refresh_and_save_media_images(
        is_movie=False, recent_only=recent_only, stop_event=stop_event
    )

    logger.info("Trailarr refreshed the images.")
    return


def _plex_headers(
    image_url: str | None, plex_url: str, plex_token: str
) -> dict[str, str] | None:
    """Return the Plex token header only for an image on the Plex server.

    An Arr item that is linked to Plex has its images on TMDB or TVDB. Those
    hosts must not get the token.
    """
    if not (image_url and plex_url and plex_token):
        return None
    # A stored URL can have no scheme. PlexAPI then uses http.
    if not plex_url.startswith(("http://", "https://")):
        plex_url = f"http://{plex_url}"
    if not image_url.startswith(f"{plex_url.rstrip('/')}/"):
        return None
    return {"X-Plex-Token": plex_token}


async def refresh_and_save_media_images(
    is_movie: bool,
    recent_only: bool = False,
    stop_event: threading.Event | None = None,
):
    if recent_only:
        # Get all media from the database that have been added/updated \
        # in the last 24 hours
        db_media_list = media_manager.read_recent(movies_only=is_movie)
    else:
        # Get all media from the database
        db_media_list = media_manager.read_all_generator(movies_only=is_movie)
    media_image_list: list[MediaImage] = []
    logger.debug(f"Refreshing images for {'movies' if is_movie else 'series'}")
    # Cache the Plex URL and token keyed by plex_connection_id to avoid
    # repeated DB reads
    plex_servers: dict[int, tuple[str, str]] = {}
    # Create MediaImage objects for each movie/series
    for db_media in db_media_list:
        if stop_event and stop_event.is_set():
            logger.info("Trailarr stopped the image refresh. A stop was requested.")
            return
        plex_url, plex_token = "", ""
        if db_media.plex_connection_id:
            conn_id = db_media.plex_connection_id
            if conn_id not in plex_servers:
                try:
                    conn = connection_manager.read(conn_id)
                    plex_servers[conn_id] = (conn.url, conn.api_key or "")
                except Exception:
                    plex_servers[conn_id] = ("", "")
            plex_url, plex_token = plex_servers[conn_id]
        poster_image = MediaImage(
            id=db_media.id,
            is_poster=True,
            image_url=db_media.poster_url,
            image_path=db_media.poster_path,
            headers=_plex_headers(
                db_media.poster_url, plex_url, plex_token
            ),
        )
        media_image_list.append(poster_image)
        fanart_image = MediaImage(
            id=db_media.id,
            is_poster=False,
            image_url=db_media.fanart_url,
            image_path=db_media.fanart_path,
            headers=_plex_headers(
                db_media.fanart_url, plex_url, plex_token
            ),
        )
        media_image_list.append(fanart_image)
    # Refresh images in the system, and/or get updated paths
    # refresh_media_images modifies the MediaImage objects in place
    await refresh_media_images(is_movie, media_image_list, stop_event)
    if stop_event and stop_event.is_set():
        logger.info("Trailarr stopped the image refresh. A stop was requested.")
        return
    logger.debug(
        f"Finished refreshing images for {'movies' if is_movie else 'series'}"
    )
    return
