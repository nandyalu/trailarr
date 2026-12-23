"""The shape of a Plex API response."""

from pydantic import (
    AliasPath,
    BaseModel,
    Field,
    field_validator,
    model_validator,
)

from utils.path_utils import pure_path

_RESOLUTION_MAP = {
    "sd": 480,
    "hd": 720,
    "fhd": 1080,
    "2k": 1440,
    "uhd": 2160,
    "4k": 2160,
    "8k": 4320,
}


def _parse_resolution(value) -> int:
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        if value.isdigit():
            return int(value)
        return _RESOLUTION_MAP.get(value.lower(), 0)
    return 0


class PlexLibrarySection(BaseModel):
    allowSync: bool = Field(default=False)
    filters: bool = Field(default=False)
    refreshing: bool = Field(default=False)
    key: str = Field(default="")
    type: str = Field(default="")
    title: str = Field(default="")
    language: str = Field(default="")
    folders: list[str] = Field(
        alias="Location",
        default_factory=list,
    )

    @field_validator("folders", mode="before")
    @classmethod
    def extract_and_filter_paths(cls, v) -> list[str]:
        if isinstance(v, list):
            return [
                loc["path"]
                for loc in v
                if isinstance(loc, dict) and "path" in loc
            ]
        return []


class PlexEpisodeLeaf(BaseModel):
    """Lightweight model for episode items returned by /allLeaves on show sections.

    Only fields needed to build the show-root folder map are captured.
    grandparentRatingKey is the show's ratingKey; media_folder is the
    immediate parent directory of the episode file. The caller groups all
    leaves by grandparentRatingKey and computes the common path to derive
    the true show-root folder (handles both seasonal and flat layouts).
    """

    grandparentRatingKey: str = Field(default="")
    parentIndex: int = Field(default=0)
    """Season number of the episode's parent season (0 = Specials)."""
    media_filename: str = Field(
        validation_alias=AliasPath("Media", 0, "Part", 0, "file"), default=""
    )
    media_folder: str = Field(default="")

    @model_validator(mode="after")
    def derive_show_folder(self):
        if self.media_filename:
            # A path on the Plex server: keep its style on any host.
            self.media_folder = str(pure_path(self.media_filename).parent)
        return self


class PlexMediaExtra(BaseModel):
    type: str = Field(default="")
    title: str = Field(default="")
    subtype: str = Field(default="")
    guid: str = Field(default="")
    resolution: int = Field(default=0)
    language: str = Field(
        default="",
        validation_alias=AliasPath(
            "Media", 0, "Part", 0, "Stream", 1, "language"
        ),
    )

    @model_validator(mode="before")
    @classmethod
    def extract_best_resolution(cls, data):
        if not isinstance(data, dict):
            return data
        best = 0
        for media in data.get("Media", []):
            if isinstance(media, dict):
                res = _parse_resolution(media.get("videoResolution", 480))
                if res > best:
                    best = res
        data["resolution"] = best
        return data


class PlexMediaItem(BaseModel):
    ratingKey: str = Field(default="")
    key: str = Field(default="")
    guid: str = Field(default="")
    slug: str = Field(default="")
    studio: str = Field(default="")
    type: str = Field(default="")
    title: str = Field(default="")
    original_title: str = Field(default="")
    summary: str = Field(default="")
    year: int = Field(default=0)
    tagline: str = Field(default="")
    thumb: str = Field(default="")
    art: str = Field(default="")
    duration: int = Field(default=0)  # stored as minutes after conversion
    originallyAvailableAt: str | None = Field(default=None)
    addedAt: int | None = Field(default=None)
    updatedAt: int | None = Field(default=None)
    media_filename: str = Field(
        validation_alias=AliasPath("Media", 0, "Part", 0, "file"), default=""
    )
    media_folder: str = Field(default="")
    locations: list[str] = Field(
        alias="Location",
        default_factory=list,
    )
    guids: list[str] = Field(
        validation_alias=AliasPath("Guid"),
        default_factory=list,
    )
    imdb_id: str | None = Field(default=None)
    tmdb_id: int | None = Field(default=None)
    tvdb_id: int | None = Field(default=None)
    extras: list[PlexMediaExtra] = Field(
        default_factory=list,
        validation_alias=AliasPath("Extras", "Metadata"),
    )
    season_count: int = Field(default=0)
    """Number of seasons the library has for a show, excluding Specials.
    Not a Plex API field — the connection manager sets it from the distinct
    episode season numbers collected during the /allLeaves pass."""

    @field_validator("locations", mode="before")
    @classmethod
    def extract_location_paths(cls, v) -> list[str]:
        if isinstance(v, list):
            return [
                loc["path"]
                for loc in v
                if isinstance(loc, dict) and "path" in loc
            ]
        return []

    @field_validator("guids", mode="before")
    @classmethod
    def extract_guids(cls, v) -> list[str]:
        if isinstance(v, list):
            return [
                guid["id"]
                for guid in v
                if isinstance(guid, dict) and "id" in guid
            ]
        return []

    @field_validator("duration", mode="before")
    @classmethod
    def convert_duration_to_minutes(cls, v) -> int:
        if not v:
            return 0
        if isinstance(v, str) and v.isdigit():
            v = int(v)
        if isinstance(v, (int, float)):
            return int(v // 60000)
        return 0

    @model_validator(mode="after")
    def extract_ids_and_folder(self):
        for guid in self.guids:
            if guid.startswith("imdb://"):
                self.imdb_id = guid.replace("imdb://", "")
            elif guid.startswith("tmdb://"):
                try:
                    self.tmdb_id = int(guid.replace("tmdb://", ""))
                except ValueError:
                    self.tmdb_id = None
            elif guid.startswith("tvdb://"):
                try:
                    self.tvdb_id = int(guid.replace("tvdb://", ""))
                except ValueError:
                    self.tvdb_id = None
        if self.media_filename:
            # Movie: derive folder from the file path (strip the filename)
            self.media_folder = "/".join(self.media_filename.split("/")[:-1])
        elif self.locations:
            # Show: Plex returns the show root folder in Location[].path
            self.media_folder = self.locations[0]
        # Strip trailing slash to stay consistent with Radarr/Sonarr stored paths
        self.media_folder = self.media_folder.rstrip("/").rstrip("\\")
        return self
