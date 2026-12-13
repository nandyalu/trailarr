"""A trailer profile: what to download, and for which media."""

from typing import Any
from pydantic import field_validator, model_validator
from sqlalchemy import Boolean, Integer
from sqlmodel import Column, Field, Relationship, String, text

# if TYPE_CHECKING:
from database.models.base import AppSQLModel
from database.models.customfilter import (
    CustomFilter,
    CustomFilterCreate,
    CustomFilterRead,
)
from database.models.video_type import (
    DEFAULT_VIDEO_TYPE,
    normalize_video_type,
)

VALID_AUDIO_FORMATS = ["aac", "ac3", "eac3", "flac", "opus", "copy"]
VALID_FILE_FORMATS = ["mkv", "mp4", "webm"]
VALID_VIDEO_FORMATS = ["h264", "h265", "vp8", "vp9", "av1", "copy"]
VALID_VIDEO_RESOLUTIONS = [0, 360, 480, 720, 1080, 1440, 2160]
VALID_SUBTITLES_FORMATS = ["srt", "vtt"]

VALID_YT_DICT = {
    "clean_title": "clean_title",
    "imdb_id": "imdb_id",
    "is_movie": "is_movie",
    "language": "language",
    "media_filename": "media_filename",
    # The season of a season unit (Phase 10). Empty for any other unit.
    "season_number": "season_number",
    "studio": "studio",
    "title": "title",
    "title_slug": "title_slug",
    "tmdb_id": "tmdb_id",
    "tvdb_id": "tvdb_id",
    "txdb_id": "txdb_id",
    "year": "year",
}

VALID_FILE_DICT = {
    "ext": "ext",
    "clean_title": "clean_title",
    "imdb_id": "imdb_id",
    "is_movie": "is_movie",
    "language": "language",
    "media_filename": "media_filename",
    "studio": "studio",
    "title": "title",
    "title_slug": "title_slug",
    "tmdb_id": "tmdb_id",
    "tvdb_id": "tvdb_id",
    "txdb_id": "txdb_id",
    "year": "year",
    "acodec": "audio_format",
    "resolution": "video_resolution",
    "vcodec": "video_format",
    "video_type": "video_type",
    "youtube_id": "youtube_id",
    "video_name": "video_name",
    # The season of a season unit (Phase 10). Empty for any other unit.
    "season_number": "season_number",
}

# The largest `Maximum Duration` a profile can ask for, in seconds. It was
# 600 until v0.14.0 (#686); bonus features often run longer.
MAX_DURATION_LIMIT = 1200


class _TrailerProfileBase(AppSQLModel):
    """
    Base model for TrailerProfile.\n
    Note: \n
        🚨DO NOT USE THIS CLASS DIRECTLY.🚨 \n
    👉Use :class:`TrailerProfile` for working with database.👈 \n
    👉Use :class:`TrailerProfileCreate` to create/update trailer profiles.👈 \n
    👉Use :class:`TrailerProfileRead` to read the data.👈
    """

    enabled: bool = True
    # A profile is for movies or for series, never both (Phase 10). The
    # profile matches only media of its kind, before its filter is read.
    for_movies: bool = Field(
        default=True,
        sa_column=Column(Boolean, server_default="1", nullable=False),
    )
    # A series profile can want one video for each season, from season 1
    # to the season count of the show (Phase 10). Season 0 (specials) is
    # not a unit.
    per_season: bool = Field(
        default=False,
        sa_column=Column(Boolean, server_default="0", nullable=False),
    )
    # The v0.15.0 upgrade could not tell whether the profile is for movies
    # or for series, so it disabled the profile. The person sets the kind
    # and saves the profile, and the mark goes away.
    needs_review: bool = Field(
        default=False,
        sa_column=Column(Boolean, server_default="0", nullable=False),
    )
    priority: int = Field(
        default=0,
        ge=0,
        le=1000,
        sa_column=Column(Integer, server_default="0", nullable=False),
    )
    # The kind of video the profile downloads: 'trailer' by default. Only
    # a trailer profile can search YouTube. Every other type comes from
    # the videos that TMDB lists (see `video_type.py`).
    video_type: str = Field(
        default=DEFAULT_VIDEO_TYPE,
        sa_column=Column(
            String, server_default=DEFAULT_VIDEO_TYPE, nullable=False
        ),
    )

    # On the base, so that TrailerProfileCreate stores the lowercase form
    # too: the update manager copies its fields into the row as they are.
    @field_validator("video_type", mode="before")
    @classmethod
    def validate_video_type(cls, v: str | None) -> str:
        return normalize_video_type(v)

    # On the base for the same reason as `validate_video_type`.
    @field_validator("language", mode="before")
    @classmethod
    def validate_language(cls, v: str | None) -> str:
        """Trim the language and store it in lower case. TMDB records
        codes in lower case, and `original` is compared in lower case
        (Phase 10)."""
        return (v or "").strip().lower()

    retry_count: int = Field(
        default=2,
        ge=0,
        le=9,
        sa_column=Column(Integer, server_default="2", nullable=False),
    )
    # File settings
    file_format: str = "mkv"
    # A new profile names its files and its folder by its type (Phase 9,
    # decision 6): `{video_type}` becomes `trailer` and `Trailers` for a
    # trailer profile, `featurette` and `Featurettes` for a featurette
    # profile. A stored profile keeps the name it has.
    file_name: str = "{title} ({year})-{video_type}.{ext}"
    folder_enabled: bool = False
    folder_name: str = "{video_type}"
    embed_metadata: bool = True
    remove_silence: bool = False
    remove_green_band: bool = False
    # Audio settings
    audio_format: str = "opus"
    audio_volume_level: int = 100
    # Video settings
    video_format: str = "vp9"
    video_resolution: int = 1080
    # Subtitle settings
    subtitles_enabled: bool = True
    subtitles_auto_generated: bool = Field(
        default=False,
        sa_column=Column(Boolean, server_default="0", nullable=False),
    )
    subtitles_format: str = "srt"
    subtitles_language: str = "en"
    # Video settings from TMDB
    # Which language of trailer to download. Empty means any language,
    # which is what every profile did before this field existed, and it is
    # the default. A language here is a filter and not a preference: a
    # profile that asks for Italian gets an Italian trailer or a search,
    # never a German one.
    language: str = Field(
        default="",
        sa_column=Column(String, server_default="", nullable=False),
    )
    # General settings
    search_query: str = "{title} {year} {is_movie} trailer"
    min_duration: int = 60
    max_duration: int = 600
    # Search YouTube when no known video suits the profile. On by default
    # for a trailer profile. Off, the profile takes known videos only (the
    # videos TMDB lists, the id from the Arr, and videos a person added)
    # and waits for TMDB when none suits it. A profile of another type
    # gets it turned off when its type changes, because a search result
    # is not checked against TMDB; a person can turn it on again.
    search_youtube: bool = Field(
        default=True,
        sa_column=Column(Boolean, server_default="1", nullable=False),
    )
    always_search: bool = Field(
        default=False,
        sa_column=Column(Boolean, server_default="0", nullable=False),
    )
    # Replace a trailer that is not a TMDB trailer with one that is. Only
    # the Download Missing Trailers task does it, and only when TMDB lists
    # a trailer in the language of the profile.
    upgrade_to_tmdb: bool = Field(
        default=False,
        sa_column=Column(Boolean, server_default="0", nullable=False),
    )
    # After an upgrade, delete the trailer that the new one replaces. When
    # False, the old file stays next to the new one.
    delete_replaced_trailer: bool = Field(
        default=True,
        sa_column=Column(Boolean, server_default="1", nullable=False),
    )
    # Also replace a trailer when nothing shows which video it is: a file
    # found on disk, or one saved before Trailarr recorded ids. Most such
    # files came from the id that Radarr reports, which is a TMDB trailer,
    # so this is off by default and they stay.
    replace_unknown_videos: bool = Field(
        default=False,
        sa_column=Column(Boolean, server_default="0", nullable=False),
    )
    exclude_words: str = Field(default="")
    include_words: str = Field(default="")
    uploader_ids: str = Field(default="")
    ytdlp_extra_options: str = Field(
        default="",
        sa_column=Column(String, server_default=text("('')"), nullable=False),
    )
    # Filter id to apply to select this profile
    custom_folder: str = "{media_folder}"
    notify_plex: bool = False
    skip_if_plex_trailer: bool = False
    skip_if_plex_trailer_resolution: int = Field(
        default=1080,
        sa_column=Column(Integer, server_default="1080", nullable=False),
    )


class TrailerProfile(_TrailerProfileBase, table=True):
    """
    Database model for TrailerProfile.\n
    Note: \n
        🚨DO NOT USE THIS CLASS OUTSIDE OF DATABASE MANAGER.🚨 \n
    👉Use :class:`TrailerProfileCreate` to create/update trailer profiles.👈 \n
    👉Use :class:`TrailerProfileRead` to read the data.👈
    """

    id: int | None = Field(default=None, primary_key=True)
    customfilter_id: int | None = Field(
        default=None,
        foreign_key="customfilter.id",
        unique=True,
        ondelete="CASCADE",
    )
    customfilter: CustomFilter = Relationship(
        cascade_delete=True, sa_relationship_kwargs={"single_parent": True}
    )

    # @classmethod
    # def from_create(cls, obj: "TrailerProfileCreate") -> "TrailerProfile":
    #     """
    #     Create a TrailerProfile instance from a TrailerProfileCreate instance.
    #     """
    #     _customfilter = CustomFilter.from_create(obj.customfilter)
    #     obj.customfilter = _customfilter  # type: ignore[assignment]
    #     _validated_obj = cls.model_validate(obj.model_dump())
    #     _validated_obj.customfilter = _customfilter
    #     return _validated_obj

    # Overriding the model_validate method to ensure
    # that the CustomFilter is validated correctly.
    # This is necessary because the CustomFilter is a nested model.
    @classmethod
    def model_validate(
        cls,
        obj: "TrailerProfile | TrailerProfileCreate | TrailerProfileRead | dict[str, Any]",
        *,
        strict: bool | None = None,
        from_attributes: bool | None = None,
        context: dict[str, Any] | None = None,
        update: dict[str, Any] | None = None,
    ) -> "TrailerProfile":
        """
        Validate the TrailerProfile model. \n
        This method ensures that the nested models are validated
        correctly before validating the TrailerProfile itself.
        """
        if isinstance(obj, dict):
            # If obj is a dict, convert it to TrailerProfileCreate
            obj = TrailerProfileCreate.model_validate(obj)
        if isinstance(obj, cls):
            # If obj is already a TrailerProfile instance, return it
            db_customfilter = obj.customfilter
        else:
            db_customfilter = CustomFilter.model_validate(obj.customfilter)
        _validated_obj = super().model_validate(
            obj.model_dump(),
            strict=strict,
            from_attributes=from_attributes,
            context=context,
            update=update,
        )
        _validated_obj.customfilter = db_customfilter
        return _validated_obj

    @classmethod
    def is_bool_field(cls, field_name: str) -> bool:
        """
        Check if the field is a boolean field.

        The answer comes from the type of the field, so a new boolean
        field is never missed. A list here missed `for_movies` and
        `per_season`, and the setting endpoint then stored the text
        'true' (Phase 10).
        """
        field = cls.model_fields.get(field_name)
        return field is not None and field.annotation is bool

    @classmethod
    def is_int_field(cls, field_name: str) -> bool:
        """
        Check if the field is an integer field. The answer comes from the
        type of the field, as for `is_bool_field`.
        """
        field = cls.model_fields.get(field_name)
        return field is not None and field.annotation is int

    @field_validator(
        "enabled",
        "folder_enabled",
        "subtitles_enabled",
        "subtitles_auto_generated",
        "search_youtube",
        "always_search",
        "upgrade_to_tmdb",
        "delete_replaced_trailer",
        "replace_unknown_videos",
        "embed_metadata",
        "remove_silence",
        "remove_green_band",
        "notify_plex",
        "skip_if_plex_trailer",
        "for_movies",
        "per_season",
        "needs_review",
        mode="before",
    )
    @classmethod
    def validate_bool(cls, v: bool | str | int) -> bool:
        if isinstance(v, str):
            v = v.lower()
            if v in ["true", "1", "yes"]:
                return True
            elif v in ["false", "0", "no"]:
                return False
        if isinstance(v, int):
            return bool(v)
        if isinstance(v, bool):
            return v
        raise ValueError(
            f"Invalid boolean value: {v}. Valid values are: True/False, 1/0,"
            " 'yes'/'no'"
        )

    @field_validator("priority", mode="after")
    @classmethod
    def validate_priority(cls, v: int) -> int:
        if 0 <= v <= 1000:
            return v
        raise ValueError(
            f"Invalid priority value: '{v}'. Valid range is 0 to 1000."
        )

    @field_validator("file_format", mode="after")
    @classmethod
    def validate_file_format(cls, v: str) -> str:
        if v in VALID_FILE_FORMATS:
            return v
        raise ValueError(
            f"Invalid file format: '{v}'. Valid formats are:"
            f" {VALID_FILE_FORMATS}"
        )

    @field_validator("file_name", mode="after")
    @classmethod
    def validate_file_name(cls, v: str) -> str:
        try:
            v.format(**VALID_FILE_DICT)
        except Exception as e:
            raise ValueError(f"Invalid file name template: '{v}'. {e}")
        return v

    @field_validator("folder_name", mode="after")
    @classmethod
    def validate_folder_name(cls, v: str) -> str:
        if bool(v.strip()):
            return v
        raise ValueError("Folder Name cannot be empty!")

    @field_validator("custom_folder", mode="after")
    @classmethod
    def validate_custom_folder(cls, v: str) -> str:
        try:
            v.format(**VALID_FILE_DICT, media_folder="media_folder")
        except Exception as e:
            raise ValueError(f"Invalid custom folder template: '{v}'. {e}")
        return v

    @field_validator("audio_format", mode="after")
    @classmethod
    def validate_audio_format(cls, v: str) -> str:
        if v in VALID_AUDIO_FORMATS:
            return v
        raise ValueError(
            f"Invalid audio format: '{v}'. Valid formats are:"
            f" {VALID_AUDIO_FORMATS}"
        )

    @field_validator("audio_volume_level", mode="after")
    @classmethod
    def validate_audio_volume_level(cls, v: int) -> int:
        if 1 <= v <= 200:
            return v
        raise ValueError(
            f"Invalid audio volume level: '{v}'. Valid range is: 1-200"
        )

    @field_validator("video_resolution", mode="after")
    @classmethod
    def validate_video_resolution(cls, v: int) -> int:
        if v in VALID_VIDEO_RESOLUTIONS:
            return v
        raise ValueError(
            f"Invalid video resolution: '{v}'. Valid resolutions are:"
            f" {VALID_VIDEO_RESOLUTIONS}"
        )

    @field_validator("skip_if_plex_trailer_resolution", mode="after")
    @classmethod
    def validate_skip_if_plex_trailer_resolution(cls, v: int) -> int:
        if v in VALID_VIDEO_RESOLUTIONS:
            return v
        raise ValueError(
            f"Invalid skip_if_plex_trailer_resolution: '{v}'. Valid resolutions"
            f" are: {VALID_VIDEO_RESOLUTIONS}"
        )

    @field_validator("video_format", mode="after")
    @classmethod
    def validate_video_format(cls, v: str) -> str:
        if v in VALID_VIDEO_FORMATS:
            return v
        raise ValueError(
            f"Invalid video format: '{v}'. Valid formats are:"
            f" {VALID_VIDEO_FORMATS}"
        )

    @field_validator("subtitles_format", mode="after")
    @classmethod
    def validate_subtitles_format(cls, v: str) -> str:
        if v in VALID_SUBTITLES_FORMATS:
            return v
        raise ValueError(
            f"Invalid subtitles format: '{v}'. Valid formats are:"
            f" {VALID_SUBTITLES_FORMATS}"
        )

    @field_validator("search_query", mode="after")
    @classmethod
    def validate_search_query(cls, v: str) -> str:
        try:
            v.format(**VALID_YT_DICT)
        except Exception as e:
            raise ValueError(f"Invalid search query template: '{v}'. {e}")
        return v

    @model_validator(mode="after")
    def validate_trailer_profile(self) -> "TrailerProfile":
        match (self.file_format):
            case "mp4":
                if self.video_format in ["vp8", "vp9"]:
                    raise ValueError(
                        "MP4 container does not support VP8/VP9 video codecs."
                    )
            case "webm":
                if self.video_format in ["h264", "h265", "hevc"]:
                    raise ValueError(
                        "WebM container does not support H264/H265 video"
                        " codecs."
                    )
                if self.audio_format != "opus":
                    raise ValueError(
                        "WebM container ONLY supports 'OPUS' audio codec."
                    )
        if self.min_duration < 30:
            raise ValueError(
                f"Invalid min_duration: '{self.min_duration}'. "
                f"Valid range is 30 to {MAX_DURATION_LIMIT} seconds."
            )
        # The old check `90 > max > 600` could never be true, so the API
        # took any value. The migration of v0.14.0 clamps stored values.
        if not 90 <= self.max_duration <= MAX_DURATION_LIMIT:
            raise ValueError(
                f"Invalid max_duration: '{self.max_duration}'. "
                f"Valid range is 90 to {MAX_DURATION_LIMIT} seconds."
            )
        if self.per_season and self.for_movies:
            # A movie has no season (Phase 10).
            raise ValueError(
                "Only a series profile can download a video for each"
                " season. Set the profile to Series first."
            )
        if self.always_search and not self.search_youtube:
            # Always Search is a mode of the search. Without the search
            # it would mean "never download".
            raise ValueError(
                "Always Search needs Search YouTube. Turn on Search YouTube"
                " first, or turn off Always Search."
            )
        if self.max_duration - self.min_duration < 60:
            raise ValueError(
                "Duration difference should be at least 60 seconds. Provided:"
                f" '{self.min_duration}' seconds (min),"
                f" '{self.max_duration}' seconds (max)."
            )
        return self


class TrailerProfileCreate(_TrailerProfileBase):
    """
    Model for creating/updating TrailerProfile.
    """

    id: int | None = None
    customfilter_id: int | None = None
    customfilter: CustomFilterCreate


class TrailerProfileRead(_TrailerProfileBase):
    """
    Model for reading TrailerProfile.
    """

    id: int
    customfilter_id: int
    customfilter: CustomFilterRead
