"""Built-in profile presets (Phase 10, decision 8).

A preset is a set of profile settings to start from. The create flow of the
profile page shows the presets. The person picks Movies or Series, a name
and a preset, and every other setting keeps its default value.
"""

from typing import Any

from pydantic import BaseModel


class ProfilePreset(BaseModel):
    """One preset: the settings it changes from the defaults."""

    key: str
    name: str
    description: str
    settings: dict[str, Any]


PRESETS: list[ProfilePreset] = [
    ProfilePreset(
        key="compact_1080p",
        name="Compact 1080p",
        description=(
            "1080p H.264 video and AAC audio in an MP4 file. The files are"
            " small, and almost every player plays them with no conversion."
        ),
        settings={
            "video_resolution": 1080,
            "video_format": "h264",
            "audio_format": "aac",
            "file_format": "mp4",
        },
    ),
    ProfilePreset(
        key="original_language",
        name="Original language",
        description=(
            "Downloads the trailer in the language that each movie or series"
            " was made in. Only TMDB says which language a trailer is in, so"
            " this needs a TMDB API key. When TMDB has no trailer in that"
            " language, Trailarr searches YouTube with the language in the"
            " search query."
        ),
        settings={
            "language": "original",
            "search_query": "{title} {year} {language} {is_movie} trailer",
        },
    ),
    ProfilePreset(
        key="extras_pack",
        name="Extras pack",
        description=(
            "Downloads a featurette from TMDB into a Featurettes folder."
            " Trailarr does not search YouTube for it. A featurette can be"
            " up to 20 minutes long."
        ),
        settings={
            "video_type": "featurette",
            "search_youtube": False,
            "folder_enabled": True,
            "max_duration": 1200,
        },
    ),
]
