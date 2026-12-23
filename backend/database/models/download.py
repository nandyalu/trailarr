"""A trailer download: where the file is, and which profile owns it."""

from datetime import datetime, timezone

from pydantic import field_validator
from sqlmodel import Boolean, Column, Field, String

from database.models.base import AppSQLModel
from database.models.video_type import (
    DEFAULT_VIDEO_TYPE,
    normalize_video_type,
)


def get_current_time():
    return datetime.now(timezone.utc)


# The video id of a download when nothing shows which video it is: a file
# that Trailarr found on disk, or one saved before Trailarr recorded ids.
UNKNOWN_YOUTUBE_ID = "unknown0000"


def is_unknown_video(youtube_id: str | None) -> bool:
    """True when nothing shows which YouTube video a download is."""
    return not youtube_id or youtube_id == UNKNOWN_YOUTUBE_ID


class DownloadBase(AppSQLModel):
    """
    Base model for Download.\n
    Note: \n
        🚨DO NOT USE THIS CLASS DIRECTLY.🚨 \n
    👉Use :class:`Download` for working with database.👈 \n
    👉Use :class:`DownloadCreate` to create/update downloads.👈 \n
    👉Use :class:`DownloadRead` to read the data.👈
    """

    # Indexed: the restore checks that no active download has a path, and
    # it runs once for each restored file (#733).
    path: str = Field(index=True)
    file_name: str
    file_hash: str
    size: int  # Size in bytes
    resolution: int  # e.g., 1080, 2160
    file_format: str  # e.g., "mp4", "mkv", "webm"
    video_format: str  # e.g., "h264", "h265", "av1"
    audio_format: str  # e.g., "aac", "ac3", "opus"
    audio_language: str | None = None  # e.g., "eng", "tel"
    subtitle_format: str | None = None  # e.g., "srt", "ass", or None
    subtitle_language: str | None = None  # e.g., "eng", or None
    duration: int = 0  # Duration in seconds
    youtube_id: str = UNKNOWN_YOUTUBE_ID
    youtube_channel: str = "unknownchannel"
    file_exists: bool = True
    profile_id: int = 0  # ID of the TrailerProfile used
    # A file found on disk that the person said is not a trailer or extra
    # for Trailarr (for example a special in an `Extras` folder). Trailarr
    # keeps the row, so the next scan does not add the file again, but no
    # profile claims it and the "no profile" warning leaves it out.
    ignored: bool = Field(
        default=False,
        sa_column=Column(Boolean, server_default="0", nullable=False),
    )
    # The kind of video this file is: 'trailer', 'teaser', 'featurette',
    # ... (see `video_type.py`). A download takes the type of its profile.
    # A file found on disk takes the type that its name and folder say.
    video_type: str = Field(
        default=DEFAULT_VIDEO_TYPE,
        sa_column=Column(
            String,
            server_default=DEFAULT_VIDEO_TYPE,
            nullable=False,
            index=True,
        ),
    )

    @field_validator("video_type", mode="before")
    @classmethod
    def validate_video_type(cls, value: str | None) -> str:
        return normalize_video_type(value)
    # The season the video is for (Phase 10). None for a movie and for a
    # video of the whole show. The path says it for a file found on disk.
    season_number: int | None = Field(default=None, index=True)
    added_at: datetime  # When trailer was downloaded (from file)
    updated_at: datetime  # When file was last modified (from file)


class Download(DownloadBase, table=True):
    """
    Database model for Download.\n
    Note: \n
        🚨DO NOT USE THIS CLASS OUTSIDE OF DATABASE MANAGER.🚨 \n
    👉Use :class:`DownloadCreate` to create/update downloads.👈 \n
    👉Use :class:`DownloadRead` to read the data.👈
    """

    id: int | None = Field(default=None, primary_key=True)
    media_id: int = Field(
        foreign_key="media.id", ondelete="CASCADE", index=True
    )

    @field_validator("added_at", "updated_at", mode="after")
    @classmethod
    def update_to_utc_to_save(cls, value: datetime) -> datetime:
        return cls.convert_to_utc(value)


class DownloadCreate(DownloadBase):
    """
    Model for creating/updating Download.
    """

    id: int | None = None
    media_id: int


class DownloadRead(DownloadBase):
    """
    Model for reading Download.
    """

    id: int
    media_id: int

    @field_validator("added_at", "updated_at", mode="after")
    @classmethod
    def correct_timezone_after_read(cls, value: datetime) -> datetime:
        return cls.set_timezone_to_utc(value)


class DownloadUpdate(AppSQLModel):
    """
    Model for updating Download.
    Only updatable fields should be included.
    """

    file_exists: bool | None = None
    updated_at: datetime | None = None
    video_type: str | None = None
