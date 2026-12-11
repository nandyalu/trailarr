"""The original language of a media item (Phase 10, step 8).

A profile with the language `original` asks for the language that each
media item was made in. The Arr gives that language as a name, and TMDB
records the language of a video as an ISO 639-1 code.
"""

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from database.models.mediavideo import MediaVideoRead, VideoSource
from database.models.trailerprofile import TrailerProfile, TrailerProfileCreate
from database.models.customfilter import CustomFilterCreate, FilterType
from services.tmdb.refresh import TMDBRefresher
from services.trailers.resolver import choose_candidates
from utils.languages import language_code, resolve_language


class TestLanguageCode:
    @pytest.mark.parametrize(
        "value, code",
        [
            ("Telugu", "te"),
            ("english", "en"),
            ("Portuguese (Brazil)", "pt"),
            ("Flemish", "nl"),
            ("Chinese", "zh"),
            ("te", "te"),
            ("pt-BR", "pt"),
            ("tel", "te"),
            ("eng", "en"),
        ],
    )
    def test_a_name_or_a_code_gives_the_iso_code(self, value, code):
        assert language_code(value) == code

    @pytest.mark.parametrize("value", ["", None, "Unknown", "Any", "Klingon"])
    def test_an_unknown_language_gives_nothing(self, value):
        assert language_code(value) == ""


class TestEveryLanguageHasA3LetterCode:
    """#787 review: Plex can give a 3-letter code for any language that
    the Arr names. Each language of the name table needs one."""

    def test_every_named_language_has_a_3_letter_code(self):
        from utils.languages import _ISO_639_2, _NAMES

        missing = set(_NAMES.values()) - set(_ISO_639_2.values())
        assert missing == set()

    @pytest.mark.parametrize(
        "code, expected",
        [("hrv", "hr"), ("ice", "is"), ("isl", "is"), ("nob", "no")],
    )
    def test_new_codes(self, code, expected):
        assert language_code(code) == expected

    def test_two_letters_that_are_not_ascii_are_no_code(self):
        assert language_code("中文") == ""


class TestResolveLanguage:
    def test_original_follows_the_media_item(self):
        assert resolve_language("original", "Telugu") == "te"
        assert resolve_language("original", "Hindi") == "hi"

    def test_original_with_an_unknown_language_takes_any(self):
        assert resolve_language("original", "Unknown") == ""
        assert resolve_language("original", None) == ""

    def test_a_code_does_not_follow_the_media_item(self):
        assert resolve_language("it", "Telugu") == "it"
        assert resolve_language("", "Telugu") == ""

    def test_a_code_in_capitals_asks_for_the_lower_case_code(self):
        """TMDB records `en`, and the resolver compares exactly."""
        assert resolve_language(" EN ", "Telugu") == "en"
        assert resolve_language("Original", "Telugu") == "te"


def _video(video_id: str, language: str | None) -> MediaVideoRead:
    now = datetime.now(timezone.utc)
    return MediaVideoRead(
        id=abs(hash(video_id)) % 100000,
        media_id=1,
        video_id=video_id,
        source=VideoSource.TMDB,
        season=None,
        video_type="trailer",
        sequence=0,
        language=language,
        name=video_id,
        official=True,
        published_at=None,
        added_at=now,
        updated_at=now,
    )


class TestTheResolverFollowsTheItem:
    VIDEOS = [_video("english1", "en"), _video("telugu1", "te")]

    def _choose(self, media_language: str | None) -> list[str]:
        profile = SimpleNamespace(always_search=False, language="original")
        with patch("services.trailers.resolver.app_settings") as settings:
            settings.tmdb_api_key = "a-key"
            chosen = choose_candidates(
                self.VIDEOS, profile, media_language=media_language
            )
        return [c.video_id for c in chosen]

    def test_a_telugu_movie_gets_the_telugu_trailer(self):
        assert self._choose("Telugu") == ["telugu1"]

    def test_an_english_movie_gets_the_english_trailer(self):
        assert self._choose("English") == ["english1"]

    def test_a_movie_of_unknown_language_takes_any_trailer(self):
        assert self._choose("Unknown") == ["english1", "telugu1"]


class TestTheRefreshAsksForTheLanguageOfTheItem:
    @pytest.mark.asyncio
    async def test_original_becomes_the_code_of_the_item(self):
        api = MagicMock(configured=True)
        api.get_videos = AsyncMock(return_value=[])
        media = SimpleNamespace(
            id=1,
            title="Baahubali",
            tmdb_id=256040,
            is_movie=True,
            season_count=0,
            language="Telugu",
        )
        with patch("services.tmdb.refresh.video_manager") as manager:
            manager.replace_source_rows.return_value = (0, 0, 0)
            refresher = TMDBRefresher(
                api, languages=["original", "it"], season_profiles=[]
            )
            await refresher.refresh_media(media)  # type: ignore[arg-type]
        assert api.get_videos.await_args.kwargs["languages"] == ["te", "it"]


def test_the_profile_stores_original_in_lower_case():
    create = TrailerProfileCreate(
        customfilter=CustomFilterCreate(
            filter_type=FilterType.TRAILER, filter_name="Original", filters=[]
        ),
        language=" Original ",
    )
    profile = TrailerProfile.model_validate(create)
    assert profile.language == "original"
