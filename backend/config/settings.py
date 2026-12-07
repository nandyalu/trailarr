"""Every application setting, read from the environment.

A setting is read once at start. A change through the API is written to the
.env file in APP_DATA_DIR and applied to the running process. A variable set
for the container wins over the stored value.
"""

from datetime import datetime, timezone
import os
import platform
import secrets

import bcrypt
from dotenv import load_dotenv, set_key

from utils.secrets import mask_secret

from config import app_logger_opts

APP_DATA_DIR = os.path.abspath(os.getenv("APP_DATA_DIR", "/config"))
ENV_PATH = f"{APP_DATA_DIR}/.env"


def _save_to_env(key: str, value: str | int | bool) -> None:
    """Save the given key-value pair to the environment variables. \n
    Args:
        key (str): Key to save.
        value (str, int, bool): Value to save. \n
    Returns:
        None"""
    os.environ[key.upper()] = str(value)
    set_key(ENV_PATH, key.upper(), str(value))
    return None


def getenv_bool(key: str, default: bool) -> bool:
    """Get the boolean value from the environment variables. \n
    Args:
        key (str): Key to get the value from.
        default (bool): Default value if the key is not found. \n
    Returns:
        bool: Value of the key from environment variables or default value."""
    return os.getenv(key.upper(), str(default)).lower() in ["true", "1"]


def getenv_int(key: str, default: int) -> int:
    """Get the integer value from the environment variables. \n
    Args:
        key (str): Key to get the value from.
        default (int): Default value if the key is not found. \n
    Returns:
        int: Value of the key from environment variables or default value."""
    return int(os.getenv(key.upper(), str(default)))


def getenv_str(key: str, default: str) -> str:
    """Get the string value from the environment variables. \n
    Args:
        key (str): Key to get the value from.
        default (str): Default value if the key is not found. \n
    Returns:
        str: Value of the key from environment variables or default value."""
    return os.getenv(key.upper(), default)


def bool_property(name: str, *, default: bool) -> property:
    """Create a boolean property with getter and setter methods. \n
    Args:
        name (str): Name of the property.
        default (bool): Default value for the property. \n
    Returns:
        property: Getter and Setter methods for the property."""

    def getter(self) -> bool:
        return getenv_bool(name, default)

    def setter(self, value: bool) -> None:
        _save_to_env(name, value)

    return property(getter, setter)


def int_property(
    name: str,
    *,
    default: int,
    min_: int | None = None,
    max_: int | None = None,
) -> property:
    """Creates an integer property with getter and setter methods. \n
    Args:
        name (str): Name of the property.
        default (int): Default value for the property.
        min (int, Optional=None): Minimum value for the property.
        max (int, Optional=None): Maximum value for the property. \n
    Returns:
        property: Getter and Setter methods for the property."""

    def getter(self) -> int:
        return getenv_int(name, default)

    def setter(self, value: int) -> None:
        # Convert to int if value is a string to handle API input
        if isinstance(value, str):
            try:
                value = int(value)
            except ValueError:
                value = default  # Use default if conversion fails
        if min_ is not None:
            value = max(min_, value)
        if max_ is not None:
            value = min(max_, value)
        # setattr(self, f"_{name.lower()}", value)
        _save_to_env(name, value)

    return property(getter, setter)


def str_property(
    name: str,
    *,
    default: str,
    valid_values: list[str] | None = None,
    formatter=None,
) -> property:
    """Creates a string property with getter and setter methods. \n
    Args:
        name (str): Name of the property.
        default (str): Default value for the property.
        valid_values (list[str] | None, Optional=None): list of valid \
            values if applicable.
        formatter (function, Optional=None): Function to format the \
            value before setting.
    Returns:
        property: Getter and Setter methods for the property."""

    def getter(self) -> str:
        return getenv_str(name, default)

    def setter(self, value: str) -> None:
        value = value.strip()
        if formatter:
            value = formatter(value)
        if valid_values and value.lower() not in valid_values:
            value = default
        # setattr(self, f"_{name.lower()}", value)
        _save_to_env(name, value)

    return property(getter, setter)


def _start_slash_only(value: str) -> str:
    """Ensure the value starts with a slash and not end with one."""
    value = value.strip()
    if not value.startswith("/"):
        value = "/" + value
    if value.endswith("/"):
        value = value[:-1]
    return value


def _hashed_webui_password(value: str, default_hash: str) -> str:
    """Return the password hash to store for the WebUI login. \n
    - An empty value gives the default password ('trailarr'). Quotes and tabs
      are removed first, so a badly escaped value also gives the default.
    - A bcrypt hash stays unchanged.
    - Any other value is plain text, and is hashed. A user can set a new
      password with the `WEBUI_PASSWORD` environment variable. bcrypt cannot
      compare a password against a value that is not a hash. \n
    Args:
        value (str): The stored or configured password value.
        default_hash (str): The hash of the default password. \n
    Returns:
        str: A bcrypt hash to store."""
    cleaned = value.replace('"', "").replace("'", "").replace("\t", "").strip()
    if not cleaned:
        return default_hash
    if cleaned.startswith("$2"):
        return cleaned
    return bcrypt.hashpw(cleaned.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def get_ytdlp_version() -> str:
    """Get the version of yt-dlp. \n
    Returns:
        str: Version of yt-dlp."""
    _ver = getenv_str("YTDLP_VERSION", "")
    # Try to get version from yt-dlp --version command
    try:
        from subprocess import check_output

        # Check for different yt-dlp installation paths
        _ytdlp_paths = [
            getenv_str(
                "YTDLP_PATH", "/usr/local/bin/yt-dlp"
            ),  # Configurable path
            "/opt/trailarr/bin/yt-dlp",  # Bare metal local install
            "/opt/trailarr/venv/bin/yt-dlp",  # Bare metal venv
            "/usr/local/bin/yt-dlp",  # Docker
            "yt-dlp",  # System PATH
        ]

        for _ytdlp_path in _ytdlp_paths:
            try:
                _ver = (
                    check_output([_ytdlp_path, "--version"])
                    .decode("utf-8")
                    .strip()
                )
                break
            except (FileNotFoundError, OSError):
                continue
        else:
            _ver = "0.0.0"  # If none of the paths work
    except Exception:
        _ver = "0.0.0"
    _save_to_env("YTDLP_VERSION", _ver)
    return _ver


class _Config:
    """Class to hold configuration settings for the application. \n
    Reads environment variables to set properties. \n
    Default values are used if environment variables are not provided/invalid.
    \n
    **DO NOT USE THIS CLASS DIRECTLY. USE `app_settings` OBJECT INSTEAD!** \n
    \n
    **Environment variables set in the system will take precedence. \
        Changing class values doesn't have any effect if relevant \
        env variable is set!** \n
    """

    _instance = None

    def __new__(cls) -> "_Config":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    _DEFAULT_DB_URL = f"sqlite:///{APP_DATA_DIR}/trailarr.db"
    _DEFAULT_FILE_NAME = "{title} - Trailer-trailer.{ext}"
    # Default WebUI user 'admin'
    _DEFAULT_WEBUI_USERNAME = "admin"
    # Default WebUI password 'trailarr' hashed
    _DEFAULT_WEBUI_PASSWORD = (
        "$2b$12$CU7h.sOkBp5RFRJIYEwXU.1LCUTD2pWE4p5nsW3k1iC9oZEGVWeum"
    )

    _VALID_LOG_LEVELS = ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]

    def __init__(self):
        # Some generic attributes for server
        self.version = getenv_str("APP_VERSION", "0.0.0")
        self.ytdlp_version = get_ytdlp_version()
        self.update_available = False
        self.update_available_ytdlp = False
        _now = datetime.now(timezone.utc)
        self.server_start_time = getenv_str("SERVER_START_TIME", f"{_now}")
        self.timezone = getenv_str("TZ", "UTC")
        self.app_data_dir = APP_DATA_DIR

        # Server platform info — used by the frontend for Plex OAuth device context
        _system = platform.system() or "Linux"
        if os.path.exists("/.dockerenv"):
            self.server_platform = "Docker"
        elif _system == "Darwin":
            self.server_platform = "macOS"
        else:
            self.server_platform = _system  # "Linux" or "Windows"
        self.server_platform_version = platform.release() or "unknown"
        self.server_model = platform.machine() or "unknown"
        self.server_hostname = platform.node() or "Trailarr"

        # Read properties from ENV variables or set default values \
        # if not present
        self.api_key = getenv_str("API_KEY", "")
        self.log_level = getenv_str("LOG_LEVEL", "INFO")
        # self.monitor_enabled = getenv_bool("MONITOR_ENABLED", True)
        self.wait_for_media = getenv_bool("WAIT_FOR_MEDIA", False)
        # Store a usable password hash for the WebUI login
        _stored_password = self.webui_password
        _webui_password = _hashed_webui_password(
            _stored_password, self._DEFAULT_WEBUI_PASSWORD
        )
        if _webui_password != _stored_password:
            self.webui_password = _webui_password
        self.yt_cookies_path = os.getenv("YT_COOKIES_PATH", "")
        self.trailer_max_duration = ""

    def as_dict(self):
        return {
            "api_key": self.api_key,
            "app_data_dir": APP_DATA_DIR,
            "app_mode": self.app_mode,
            "app_theme": self.app_theme,
            "create_missing_folders": self.create_missing_folders,
            "delete_corrupted_trailers": self.delete_corrupted_trailers,
            "delete_trailer_connection": self.delete_trailer_connection,
            "files_full_scan": self.files_full_scan,
            "delete_trailer_media": self.delete_trailer_media,
            "downloads_enabled": self.downloads_enabled,
            "ffmpeg_timeout": self.ffmpeg_timeout,
            "gpu_available_nvidia": self.gpu_available_nvidia,
            "gpu_available_intel": self.gpu_available_intel,
            "gpu_available_amd": self.gpu_available_amd,
            "gpu_enabled_nvidia": self.gpu_enabled_nvidia,
            "gpu_enabled_intel": self.gpu_enabled_intel,
            "gpu_enabled_amd": self.gpu_enabled_amd,
            "log_level": self.log_level,
            "monitor_enabled": self.monitor_enabled,
            "setup_completed": self.setup_completed,
            "tmdb_api_key": mask_secret(self.tmdb_api_key),
            "server_hostname": self.server_hostname,
            "server_model": self.server_model,
            "server_platform": self.server_platform,
            "server_platform_version": self.server_platform_version,
            "server_start_time": self.server_start_time,
            "timezone": self.timezone,
            "update_available": self.update_available,
            "update_available_ytdlp": self.update_available_ytdlp,
            "update_ytdlp": self.update_ytdlp,
            "ytdlp_nightly": self.ytdlp_nightly,
            "url_base": self.url_base,
            "version": self.version,
            "wait_for_media": self.wait_for_media,
            "webui_disable_auth": self.webui_disable_auth,
            "webui_username": self.webui_username,
            "yt_cookies_path": self.yt_cookies_path,
            "ytdlp_version": self.ytdlp_version,
        }

    @property
    def api_key(self):
        """API Key for the application. \n
        Reads the value from environment variable 'API_KEY' if present. \n
        If not present, generates a new API Key and returns it. \n
        Setting it to empty string will also generate a new API Key. \n
        Valid values would be any string of length 32."""
        return self._api_key

    def __generate_api_key(self) -> str:
        """Generate a new API Key of 32 characters and return it."""
        _key = secrets.token_hex(16)
        if len(_key) != 32:  # Ensure the key is 32 characters long
            return self.__generate_api_key()
        return _key

    @api_key.setter
    def api_key(self, value: str):
        if not value or len(value) < 32:
            value = self.__generate_api_key()  # Generate a new key
        self._api_key = value
        _save_to_env("API_KEY", self._api_key)

    @property
    def app_data_dir(self):
        """Application data directory. \n
        Default is '/config'. \n
        Can be changed to any directory path with docker ENV variable. \n
        **Cannot be changed here!**"""
        return APP_DATA_DIR

    @app_data_dir.setter
    def app_data_dir(self, value: str):
        pass

    @property
    def app_mode(self) -> str:
        """App Running Mode:
        - Docker
        - Direct Linux
        """
        return os.getenv("APP_MODE", "Direct")

    @property
    def log_level(self):
        """Log level for the application. \n
        Default is INFO. \n
        Valid values are DEBUG, INFO, WARNING, ERROR, CRITICAL."""
        return self._log_level

    @log_level.setter
    def log_level(self, value: str):
        if value.upper() not in self._VALID_LOG_LEVELS:
            value = "INFO"
        self._log_level = value.upper()
        app_logger_opts.set_logger_level(self._log_level)
        _save_to_env("LOG_LEVEL", self._log_level)

    testing = bool_property("TESTING", default=False)
    """Testing mode for the application. \n
        - Default is False. \n
        - Valid values are True/False."""

    @property
    def database_url(self):
        """Database URL for the application. \n
        Default is 'sqlite:////config/trailarr.db'. \n
        Valid values are any database URL."""
        # return self._database_url
        return self._DEFAULT_DB_URL

    # @database_url.setter
    # def database_url(self, value: str):
    #     if not value:
    #         value = self._DEFAULT_DB_URL
    #     # If APP_DATA_DIR has updated, and database_url is default,
    #     #    update it to new path
    #     # If ENV DATABASE_URL is modified by user, don't update it
    #     _untouched_db_url = "sqlite:////data/trailarr.db"
    #     if value == _untouched_db_url:
    #         value = self._DEFAULT_DB_URL
    #     self._database_url = value
    #     self._save_to_env("DATABASE_URL", self._database_url)

    app_theme = str_property(
        "APP_THEME", default="auto", valid_values=["light", "dark", "auto"]
    )
    """Application theme for the WebUI.
        - Default is 'auto'.
        - Valid values are 'light', 'dark', 'auto'."""

    delete_corrupted_trailers = bool_property(
        "DELETE_CORRUPTED_TRAILERS", default=True
    )
    """Delete corrupted trailers during trailer cleanup task.
        - Default is True.
        - Valid values are True/False."""

    files_full_scan = bool_property("FILES_FULL_SCAN", default=False)
    """Force a full scan of all media folders on the next run, bypassing the
        folder-change optimisation. Auto-resets to False after the scan completes.
        - Default is False.
        - Valid values are True/False."""

    ffmpeg_timeout = int_property(
        "FFMPEG_TIMEOUT", default=15, min_=10, max_=300
    )
    """Timeout for ffmpeg operations in minutes.
        - Default is 15 minutes. Minimum is 10, Maximum is 300.
        - Valid values are integers."""

    monitor_enabled = bool_property("MONITOR_ENABLED", default=True)
    """Monitor enabled for the application.
        - Default is True.
        - Valid values are True/False."""

    downloads_enabled = bool_property("DOWNLOADS_ENABLED", default=True)

    setup_guide_open = bool_property("SETUP_GUIDE_OPEN", default=False)
    """Whether this installation was empty when Trailarr first looked.
        - True keeps the setup guide open until the user finishes or skips
          it, also after the guide adds the first connection.
        - Trailarr sets it once, on an installation with no connection and
          no media. An upgrade never gets it."""

    setup_completed = bool_property("SETUP_COMPLETED", default=False)
    """Whether the first-run setup is behind this installation.
        - False shows the setup guide on a fresh install.
        - A startup pass sets it on an installation that already has a
          connection or any media, so an upgrade never sees the guide.
        - Finishing or skipping the guide sets it."""
    """Whether the scheduled download task actually downloads (Phase 3).
        When False the app runs in PREVIEW mode: the task computes and
        publishes what it WOULD download but downloads nothing. Scans,
        syncs and attribution keep running (they feed the preview), and
        manual downloads still work (explicit user intent).
        - Default is True.
        - Valid values are True/False."""

    wait_for_media = bool_property("WAIT_FOR_MEDIA", default=False)
    """Wait for media to be available.
        - Default is False.
        - Valid values are True/False."""

    create_missing_folders = bool_property(
        "CREATE_MISSING_FOLDERS", default=False
    )
    """Create the media folder when it does not exist on disk.
        - Default is False (media with a missing folder is skipped).
        - Only applies when the storage is reachable — a folder is never
          created on an unavailable drive or network share.
        - Valid values are True/False."""

    delete_trailer_connection = bool_property(
        "DELETE_TRAILER_CONNECTION", default=False
    )
    """Delete trailer when media is deleted in Connection.
        - Default is False.
        - Valid values are True/False."""

    delete_trailer_media = bool_property("DELETE_TRAILER_MEDIA", default=False)
    """Delete trailer only when media is also deleted on disk.
        - Default is False.
        - Valid values are True/False.
        - This setting works only if `DELETE_TRAILER_CONNECTION` is True."""

    webui_disable_auth = bool_property("WEBUI_DISABLE_AUTH", default=False)
    """Disable authentication for WebUI.
        - Default is False.
        - Valid values are True/False."""

    webui_username = str_property(
        "WEBUI_USERNAME", default=_DEFAULT_WEBUI_USERNAME
    )
    """Username for the WebUI.
    - Default is 'admin'.
    - Valid values are any strings."""

    webui_password = str_property(
        "WEBUI_PASSWORD", default=_DEFAULT_WEBUI_PASSWORD
    )
    """Password for the WebUI (hashed and stored).
        - Default is 'trailarr'.
        - Valid values are any hashed string of password."""

    yt_cookies_path = str_property("YT_COOKIES_PATH", default="")

    tmdb_api_key = str_property("TMDB_API_KEY", default="")
    """The TMDB API key or read access token of the user.
        - Default is empty, and an empty key turns the TMDB lookup off.
        - The API answers with a masked value, never the key itself."""
    """Path to the YouTube cookies file.
        - Default is empty string.
        - Valid values are any file path."""

    gpu_available_amd = bool_property("GPU_AVAILABLE_AMD", default=False)
    """AMD GPU available for hardware acceleration (AMF).
        - Value is set during container startup based on availability.
        - Default is False.
        - Valid values are True/False."""

    gpu_available_intel = bool_property("GPU_AVAILABLE_INTEL", default=False)
    """Intel GPU available for hardware acceleration (VAAPI).
        - Value is set during container startup based on availability.
        - Default is False.
        - Valid values are True/False."""

    gpu_available_nvidia = bool_property("GPU_AVAILABLE_NVIDIA", default=False)
    """NVIDIA GPU available for hardware acceleration.
        - Value is set during container startup based on availability.
        - Default is False.
        - Valid values are True/False."""

    gpu_enabled_amd = bool_property("GPU_ENABLED_AMD", default=True)
    """Enable AMD GPU hardware acceleration (AMF).
        - Default is True (enabled if available).
        - Valid values are True/False."""

    gpu_enabled_intel = bool_property("GPU_ENABLED_INTEL", default=True)
    """Enable Intel GPU hardware acceleration (VAAPI).
        - Default is True (enabled if available).
        - Valid values are True/False."""

    gpu_enabled_nvidia = bool_property("GPU_ENABLED_NVIDIA", default=True)
    """Enable NVIDIA GPU hardware acceleration.
        - Default is True (enabled if available).
        - Valid values are True/False."""

    update_ytdlp = bool_property("UPDATE_YTDLP", default=False)
    """Update yt-dlp binary on startup.
        - Default is False.
        - Valid values are True/False."""

    ytdlp_nightly = bool_property("YTDLP_NIGHTLY", default=False)
    """Update yt-dlp to the latest nightly build instead of stable.
        - Only applies when update_ytdlp is True.
        - Default is False.
        - Valid values are True/False."""

    url_base = str_property(
        "URL_BASE", default="", formatter=_start_slash_only
    )
    """URL Base for the application for use with reverse proxy.
        - Default is empty string.
        - If a value is provided, app will start with that url_base as \
            root path."""

    ffmpeg_path = str_property("FFMPEG_PATH", default="/usr/local/bin/ffmpeg")
    """Path to ffmpeg binary.
        - Default is /usr/local/bin/ffmpeg (Docker).
        - For bare metal installations, this should point to local ffmpeg installation.
        - Valid values are any valid file path to ffmpeg binary."""

    ffprobe_path = str_property(
        "FFPROBE_PATH", default="/usr/local/bin/ffprobe"
    )
    """Path to ffprobe binary.
        - Default is /usr/local/bin/ffprobe (Docker).
        - For bare metal installations, this should point to local ffprobe installation.
        - Valid values are any valid file path to ffprobe binary."""

    ytdlp_path = str_property("YTDLP_PATH", default="/usr/local/bin/yt-dlp")
    """Path to yt-dlp binary.
        - Default is /usr/local/bin/yt-dlp (Docker).
        - For bare metal installations, this should point to local yt-dlp installation.
        - Valid values are any valid file path to yt-dlp binary."""

    deno_path = str_property("DENO_PATH", default="")
    """Path to the Deno binary (JavaScript runtime for yt-dlp).
        - Default is empty: yt-dlp finds Deno on the system PATH (Docker).
        - For direct installations, set this when Deno is not on PATH.
        - Valid values are any valid file path to the Deno binary."""

    # def resolve_closest_resolution(self, value: str | int) -> int:
    #     """Resolve the closest resolution for the given value. \n
    #     Returns the closest resolution as an integer. \n
    #     Args:
    #         - value: Resolution as a string or integer (ex: 1080 or UHD) \n
    #     Returns:
    #         - int: Closest resolution as an int, returns default resolution \
    #             if input value is invalid.
    #     """
    #     if not isinstance(value, (str, int)):
    #         try:
    #             value = str(value)
    #         except ValueError:
    #             return self._DEFAULT_RESOLUTION

    #     resolution = 1080
    #     if isinstance(value, int):
    #         resolution = value

    #     if isinstance(value, str):
    #         # Check if value is like HD/UHD etc.
    #         if value.upper() in RESOLUTION_DICT:
    #             resolution = RESOLUTION_DICT[value.upper()]
    #             return resolution
    #         # Else, Convert to lowercase and remove 'p' from the end if present
    #         resolution = value.lower()
    #         resolution = resolution.rstrip("p")
    #         if not resolution.isdigit():
    #             return self._DEFAULT_RESOLUTION
    #         resolution = int(resolution)

    #     # If resolution is valid, return it
    #     if resolution in self._VALID_RESOLUTIONS:
    #         return resolution
    #     # Find the closest resolution. Ex: 1079 -> 1080
    #     closest_resolution = min(
    #         self._VALID_RESOLUTIONS, key=lambda res: abs(res - resolution)
    #     )
    #     return closest_resolution


# Load environment variables, do not override system environment variables
load_dotenv(dotenv_path=ENV_PATH, override=False)
# Create Config object to be used in the application
app_settings = _Config()
