"""Season videos on disk (Phase 10, step 6).

- R3: the video of a season unit goes into the season folder of the show,
  in front of the type folder. An existing season folder is used, whatever
  its name; else Trailarr creates `Season NN`.
- The `{season_number}` token in a file name and in a custom folder.
- W6: attribution and the disk scan give a per-season profile one file
  for each season.
"""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from database.models.video_type import season_of_folder
from services.profiles import pick_profile_for_download, unit_taken
from services.trailers.trailer_file import (
    get_trailer_filename,
    move_trailer_to_folder,
    season_folder,
)
from tasks.download_attribution import attribute_unattributed_downloads


def _series(folder: Path):
    media = MagicMock()
    media.id = 4
    media.title = "Game of Thrones"
    media.year = 2011
    media.is_movie = False
    media.folder_path = str(folder)
    media.media_filename = ""
    media.model_dump.return_value = {
        "id": 4,
        "title": "Game of Thrones",
        "year": 2011,
        "is_movie": False,
        "folder_path": str(folder),
        "media_filename": "",
    }
    return media


def _profile(**kw):
    profile = MagicMock()
    profile.id = 2
    profile.file_name = "{title}-trailer.{ext}"
    profile.file_format = "mkv"
    profile.folder_enabled = True
    profile.folder_name = "Trailers"
    profile.custom_folder = "{media_folder}"
    profile.video_resolution = 1080
    profile.video_format = "h264"
    profile.audio_format = "aac"
    profile.video_type = "trailer"
    for key, value in kw.items():
        setattr(profile, key, value)
    return profile


def _source(tmp_path: Path) -> Path:
    src = tmp_path / "tmp" / "download.mkv"
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_bytes(b"video")
    return src


class TestSeasonOfFolder:
    @pytest.mark.parametrize(
        "name,season",
        [
            ("Season 1", 1),
            ("Season 01", 1),
            ("season02", 2),
            ("S03", 3),
            ("Season 0", 0),
            ("Specials", None),
            ("Trailers", None),
        ],
    )
    def test_names(self, name, season):
        assert season_of_folder(name) == season


class TestSeasonFolder:
    def test_an_existing_folder_is_used_whatever_its_name(self, tmp_path):
        (tmp_path / "Season 1").mkdir()
        (tmp_path / "S02").mkdir()
        assert season_folder(tmp_path, 1) == tmp_path / "Season 1"
        assert season_folder(tmp_path, 2) == tmp_path / "S02"

    def test_a_missing_season_gets_season_nn(self, tmp_path):
        (tmp_path / "Season 1").mkdir()
        assert season_folder(tmp_path, 3) == tmp_path / "Season 03"

    def test_a_file_named_like_a_season_is_not_a_folder(self, tmp_path):
        (tmp_path / "Season 02").write_text("not a folder")
        (tmp_path / "Season 2").mkdir()
        assert season_folder(tmp_path, 2) == tmp_path / "Season 2"


class TestPlacement:
    def test_a_season_video_goes_into_season_and_type_folder(self, tmp_path):
        show = tmp_path / "Game of Thrones"
        (show / "Season 2").mkdir(parents=True)
        path = move_trailer_to_folder(
            _source(tmp_path), _series(show), _profile(), season=2
        )
        assert Path(path) == show / "Season 2" / "Trailers" / (
            "Game of Thrones-trailer.mkv"
        )
        assert Path(path).read_bytes() == b"video"

    def test_a_show_with_no_season_folders_gets_one(self, tmp_path):
        show = tmp_path / "Game of Thrones"
        show.mkdir()
        path = move_trailer_to_folder(
            _source(tmp_path), _series(show), _profile(), season=3
        )
        assert Path(path).parent == show / "Season 03" / "Trailers"

    def test_without_a_type_folder_the_video_is_in_the_season_folder(
        self, tmp_path
    ):
        show = tmp_path / "Game of Thrones"
        (show / "Season 01").mkdir(parents=True)
        path = move_trailer_to_folder(
            _source(tmp_path),
            _series(show),
            _profile(folder_enabled=False),
            season=1,
        )
        assert Path(path).parent == show / "Season 01"

    def test_the_show_video_stays_where_it_was(self, tmp_path):
        show = tmp_path / "Game of Thrones"
        (show / "Season 01").mkdir(parents=True)
        path = move_trailer_to_folder(
            _source(tmp_path), _series(show), _profile()
        )
        assert Path(path).parent == show / "Trailers"

    def test_a_custom_folder_uses_the_token(self, tmp_path):
        base = tmp_path / "extras"
        profile = _profile(
            custom_folder=str(base) + "/{title}/S{season_number:02}"
        )
        path = move_trailer_to_folder(
            _source(tmp_path), _series(tmp_path / "show"), profile, season=4
        )
        assert Path(path).parent == base / "Game of Thrones" / "S04"


class TestFileNameToken:
    def test_the_season_number_in_a_file_name(self, tmp_path):
        profile = _profile(
            file_name="{title} - Season {season_number}-trailer.{ext}"
        )
        name = get_trailer_filename(
            _series(tmp_path), profile, "mkv", 1, season=2
        )
        assert name == "Game of Thrones - Season 2-trailer.mkv"


def _per_season(profile_id=2, per_season=True):
    return SimpleNamespace(
        id=profile_id,
        priority=profile_id,
        for_movies=False,
        per_season=per_season,
        video_type="trailer",
        customfilter=SimpleNamespace(
            filter_name=f"Profile {profile_id}", filters=[]
        ),
    )


class TestOneFilePerSeason:
    def test_unit_taken(self):
        used = {(2, 1)}
        assert unit_taken(_per_season(), 1, used)
        assert not unit_taken(_per_season(), 2, used)
        # A profile that is not per-season has one unit: any download.
        assert unit_taken(_per_season(per_season=False), None, used)

    def test_the_scan_picks_the_profile_for_each_new_season(self):
        media = SimpleNamespace(is_movie=False)
        profiles = [_per_season()]
        with patch("services.profiles.matches_filters", return_value=True):
            assert pick_profile_for_download(
                media, profiles, {(2, 1)}, season_number=2
            ) == 2
            assert pick_profile_for_download(
                media, profiles, {(2, 1)}, season_number=1
            ) == 0

    @pytest.mark.asyncio
    async def test_attribution_gives_each_season_file_its_unit(self):
        def download(download_id, season):
            return SimpleNamespace(
                id=download_id,
                media_id=4,
                profile_id=0,
                season_number=season,
                file_exists=True,
                file_name=f"s{season}-trailer.mkv",
                video_type="trailer",
            )

        downloads = [download(1, 1), download(2, 2), download(3, 2)]
        media = SimpleNamespace(
            id=4,
            title="Game of Thrones",
            downloads=downloads,
            is_movie=False,
            monitor=False,
        )
        pkg = "tasks.download_attribution"
        with (
            patch(
                f"{pkg}.download_manager.read_unattributed",
                return_value=downloads,
            ),
            patch(
                f"{pkg}.trailerprofile_manager.get_trailerprofiles",
                return_value=[_per_season()],
            ),
            patch(f"{pkg}.media_manager.read", return_value=media),
            patch(f"{pkg}.download_manager.update_profile_id") as update,
        ):
            await attribute_unattributed_downloads()

        # The second file of season 2 is an extra: it stays unowned.
        assert [c.args for c in update.call_args_list] == [(1, 2), (2, 2)]
