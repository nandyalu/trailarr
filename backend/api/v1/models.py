"""Request and response shapes that belong to the API, not the database."""

from pydantic import BaseModel

# THESE MODELS ARE ONLY FOR API RESPONSES


class BatchUpdate(BaseModel):
    media_ids: list[int]
    action: str
    profile_id: int | None = None
    # The tag for the `tag` and `untag` actions (#491).
    tag_id: int | None = None


class ErrorResponse(BaseModel):
    message: str


class InflightDownload(BaseModel):
    """A media item with a trailer download currently in flight.

    Runtime state (Phase 3): sourced from the in-memory registry, never the
    database — restarting the app empties it by construction.
    `queued` is True when the download waits for another download to
    finish (H27).
    """

    media_id: int
    profile_id: int
    queued: bool = False


class Log(BaseModel):
    datetime: str
    level: str
    filename: str
    lineno: int
    module: str
    message: str
    raw_log: str


class SearchMedia(BaseModel):
    id: int
    title: str
    year: int
    imdb_id: str | None
    txdb_id: str | None
    is_movie: bool
    poster_path: str | None


class Settings(BaseModel):
    api_key: str
    app_data_dir: str
    app_mode: str
    app_theme: str
    delete_corrupted_trailers: bool
    delete_trailer_connection: bool
    delete_trailer_media: bool
    downloads_enabled: bool
    ffmpeg_timeout: int
    files_full_scan: bool
    gpu_available_amd: bool
    gpu_available_intel: bool
    gpu_available_nvidia: bool
    gpu_enabled_amd: bool
    gpu_enabled_intel: bool
    gpu_enabled_nvidia: bool
    log_level: str
    monitor_enabled: bool
    setup_completed: bool
    tmdb_api_key: str  # Masked; the key itself never leaves the server
    server_hostname: str
    server_model: str
    server_platform: str
    server_platform_version: str
    server_start_time: str
    timezone: str
    update_available: bool
    update_available_ytdlp: bool
    update_ytdlp: bool
    ytdlp_nightly: bool
    url_base: str
    version: str
    wait_for_media: bool
    create_missing_folders: bool
    webui_disable_auth: bool
    webui_username: str
    yt_cookies_path: str
    ytdlp_version: str


class UpdateSetting(BaseModel):
    key: str
    value: int | str | bool


class UpdateLogin(BaseModel):
    current_password: str
    new_username: str | None
    new_password: str | None
