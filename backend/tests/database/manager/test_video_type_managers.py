"""Manager rules for video types — plans/phase-09-video-types.md.

- A profile that changes its type takes its downloads with it (W1).
- The TMDB refresh replaces every type in one call, so a video that TMDB
  moves from Teaser to Trailer changes its row ("What Phase 8 left").
- A download found on disk takes the type of its name, and a manual
  assignment records the type of the profile.
"""

import uuid
from datetime import datetime, timezone

import pytest
from sqlmodel import Session

import database.manager.download as download_manager
import database.manager.media as media_manager
import database.manager.mediavideo as video_manager
import database.manager.trailerprofile as profile_manager
from database.engine import write_session
from database.models.connection import ArrType, Connection
from database.models.customfilter import CustomFilterCreate, FilterType
from database.models.filter import FilterCondition, FilterCreate
from database.models.download import DownloadCreate
from database.models.media import MediaCreate
from database.models.mediavideo import MediaVideoCreate, VideoSource
from database.models.trailerprofile import TrailerProfileCreate

NOW = datetime(2026, 10, 7, tzinfo=timezone.utc)


@write_session
def _make_connection(*, _session: Session = None) -> Connection:  # type: ignore
    conn = Connection(
        name=f"Type Test {uuid.uuid4().hex[:8]}",
        arr_type=ArrType.RADARR,
        url="http://localhost:7878",
        api_key="test_key",
        monitor_new_media=True,
    )
    _session.add(conn)
    _session.commit()
    _session.refresh(conn)
    return conn


@pytest.fixture
def media_id() -> int:
    conn = _make_connection()
    media = media_manager.create(
        MediaCreate(
            connection_id=conn.id,  # type: ignore[arg-type]
            arr_id=91001,
            is_movie=True,
            title="Type Movie",
            txdb_id=f"type-{uuid.uuid4().hex[:8]}",
        )
    )
    return media.id


def _profile_create(video_type: str = "trailer") -> TrailerProfileCreate:
    # A filter that matches no media, so the attribution tests of other
    # files never pick this profile up.
    return TrailerProfileCreate(
        video_type=video_type,
        customfilter=CustomFilterCreate(
            filter_name=f"Type Profile {uuid.uuid4().hex[:6]}",
            filter_type=FilterType.TRAILER,
            filters=[
                FilterCreate(
                    filter_by="txdb_id",
                    filter_condition=FilterCondition.EQUALS,
                    filter_value="phase9-type-scope",
                )
            ],
        ),
    )


def _download(media_id: int, profile_id: int, name: str, **kw) -> DownloadCreate:
    return DownloadCreate(
        media_id=media_id,
        path=f"/nonexistent/{name}",
        file_name=name,
        file_hash="",
        size=1,
        resolution=1080,
        file_format="mkv",
        video_format="h264",
        audio_format="aac",
        profile_id=profile_id,
        added_at=NOW,
        updated_at=NOW,
        **kw,
    )


class TestProfileTypeChangeRelabelsDownloads:
    def test_update_relabels_the_downloads_of_the_profile(self, media_id):
        profile = profile_manager.create_trailerprofile(_profile_create())
        download_manager.create(_download(media_id, profile.id, "a.mkv"))
        download_manager.create(
            _download(media_id, profile.id, "b.mkv", video_type="teaser")
        )
        other = profile_manager.create_trailerprofile(_profile_create())
        download_manager.create(_download(media_id, other.id, "c.mkv"))

        update = _profile_create("featurette")
        update.customfilter.filter_name = profile.customfilter.filter_name
        profile_manager.update_trailerprofile(profile.id, update)

        rows = {
            d.file_name: d.video_type
            for d in download_manager.read_by_media_id(media_id)
        }
        assert rows["a.mkv"] == "featurette"
        assert rows["b.mkv"] == "featurette"
        assert rows["c.mkv"] == "trailer"

    def test_a_single_setting_update_relabels_too(self, media_id):
        profile = profile_manager.create_trailerprofile(_profile_create())
        download_manager.create(_download(media_id, profile.id, "d.mkv"))

        profile_manager.update_trailerprofile_setting(
            profile.id, "video_type", "clip"
        )

        [row] = download_manager.read_by_profile_id(profile.id)
        assert row.video_type == "clip"

    def test_no_change_no_write(self, media_id):
        profile = profile_manager.create_trailerprofile(_profile_create())
        download_manager.create(
            _download(media_id, profile.id, "e.mkv", video_type="teaser")
        )
        profile_manager.update_trailerprofile_setting(
            profile.id, "priority", 5
        )
        [row] = download_manager.read_by_profile_id(profile.id)
        assert row.video_type == "teaser"


class TestManualAssignRecordsTheType:
    def test_update_profile_id_takes_the_type(self, media_id):
        row = download_manager.create(
            _download(media_id, 0, "f.mkv", video_type="featurette")
        )
        download_manager.update_profile_id(row.id, 7, video_type="trailer")
        assert download_manager.read(row.id).video_type == "trailer"
        assert download_manager.read(row.id).profile_id == 7

    def test_without_a_type_the_row_keeps_its_own(self, media_id):
        row = download_manager.create(
            _download(media_id, 0, "g.mkv", video_type="featurette")
        )
        download_manager.update_profile_id(row.id, 7)
        assert download_manager.read(row.id).video_type == "featurette"


def _video(media_id: int, video_id: str, video_type: str, **kw):
    return MediaVideoCreate(
        media_id=media_id,
        video_id=video_id,
        source=VideoSource.TMDB,
        video_type=video_type,
        sequence=kw.pop("sequence", 0),
        language="en",
        name=kw.pop("name", video_id),
        official=True,
    )


class TestReplaceSourceRowsAcrossTypes:
    def test_one_call_covers_every_type(self, media_id):
        video_manager.replace_source_rows(
            media_id,
            VideoSource.TMDB,
            [
                _video(media_id, "t1", "trailer"),
                _video(media_id, "f1", "featurette"),
            ],
            video_type=None,
        )
        rows = {v.video_id: v for v in video_manager.read_for_media(media_id)}
        assert rows["t1"].video_type == "trailer"
        assert rows["f1"].video_type == "featurette"

    def test_a_video_that_tmdb_moves_to_another_type_changes_its_row(
        self, media_id
    ):
        """The unique key is (media_id, video_id). A per-type call would
        try to insert the moved video again and raise."""
        video_manager.replace_source_rows(
            media_id,
            VideoSource.TMDB,
            [_video(media_id, "v1", "teaser")],
            video_type=None,
        )
        added, updated, removed = video_manager.replace_source_rows(
            media_id,
            VideoSource.TMDB,
            [_video(media_id, "v1", "trailer")],
            video_type=None,
        )
        assert (added, updated, removed) == (0, 1, 0)
        [row] = video_manager.read_for_media(media_id)
        assert row.video_type == "trailer"

    def test_a_list_of_one_type_leaves_the_other_types_alone(self, media_id):
        video_manager.replace_source_rows(
            media_id,
            VideoSource.TMDB,
            [
                _video(media_id, "t1", "trailer"),
                _video(media_id, "f1", "featurette"),
            ],
            video_type=None,
        )
        # The SEARCH source writes trailers only, as before.
        video_manager.replace_source_rows(
            media_id,
            VideoSource.SEARCH,
            [
                MediaVideoCreate(
                    media_id=media_id,
                    video_id="s1",
                    source=VideoSource.SEARCH,
                    sequence=0,
                    name="",
                    official=False,
                )
            ],
        )
        rows = {v.video_id: v for v in video_manager.read_for_media(media_id)}
        assert set(rows) == {"t1", "f1", "s1"}

    def test_read_candidates_filters_by_type(self, media_id):
        video_manager.replace_source_rows(
            media_id,
            VideoSource.TMDB,
            [
                _video(media_id, "t1", "trailer"),
                _video(media_id, "f1", "featurette"),
                _video(media_id, "f2", "featurette", sequence=1),
            ],
            video_type=None,
        )
        assert [
            v.video_id for v in video_manager.read_candidates(media_id)
        ] == ["t1"]
        assert [
            v.video_id
            for v in video_manager.read_candidates(
                media_id, video_type="featurette"
            )
        ] == ["f1", "f2"]


class TestTheStoredFormOnEveryWritePath:
    """Copilot review on #701: a type sent as 'Featurette' must be stored
    as 'featurette' on every path, because the resolver reads rows by the
    exact value."""

    def test_the_single_setting_update_normalizes(self, media_id):
        profile = profile_manager.create_trailerprofile(_profile_create())
        download_manager.create(_download(media_id, profile.id, "n.mkv"))
        profile_manager.update_trailerprofile_setting(
            profile.id, "video_type", "Featurette"
        )
        assert profile_manager.get_trailerprofile(profile.id).video_type == (
            "featurette"
        )
        [row] = download_manager.read_by_profile_id(profile.id)
        assert row.video_type == "featurette"

    def test_the_full_update_normalizes(self, media_id):
        profile = profile_manager.create_trailerprofile(_profile_create())
        update = _profile_create("BEHIND_THE_SCENES")
        assert update.video_type == "behind_the_scenes"
        update.customfilter.filter_name = profile.customfilter.filter_name
        updated = profile_manager.update_trailerprofile(profile.id, update)
        assert updated.video_type == "behind_the_scenes"

    def test_create_normalizes(self):
        profile = profile_manager.create_trailerprofile(
            _profile_create("Clip")
        )
        assert profile.video_type == "clip"


class TestAddUserVideoTakesTheChosenType:
    def test_taking_over_a_tmdb_trailer_as_a_featurette(self, media_id):
        video_manager.replace_source_rows(
            media_id,
            VideoSource.TMDB,
            [_video(media_id, "v1", "trailer")],
            video_type=None,
        )
        row = video_manager.add_user_video(
            media_id, "v1", video_type="featurette"
        )
        assert row.source == VideoSource.USER
        assert row.video_type == "featurette"
        assert [
            v.video_id
            for v in video_manager.read_candidates(
                media_id, video_type="featurette"
            )
        ] == ["v1"]

    def test_read_candidates_of_every_type(self, media_id):
        video_manager.replace_source_rows(
            media_id,
            VideoSource.TMDB,
            [
                _video(media_id, "t1", "trailer"),
                _video(media_id, "f1", "featurette"),
            ],
            video_type=None,
        )
        assert {
            v.video_id
            for v in video_manager.read_candidates(media_id, video_type=None)
        } == {"t1", "f1"}


class TestLeavingTheTrailerTypeTurnsTheSearchOff:
    def test_a_single_setting_type_change(self):
        profile = profile_manager.create_trailerprofile(_profile_create())
        profile_manager.update_trailerprofile_setting(
            profile.id, "always_search", True
        )
        updated = profile_manager.update_trailerprofile_setting(
            profile.id, "video_type", "featurette"
        )
        assert updated.search_youtube is False
        assert updated.always_search is False

    def test_a_full_update_type_change(self):
        profile = profile_manager.create_trailerprofile(_profile_create())
        update = _profile_create("clip")
        update.customfilter.filter_name = profile.customfilter.filter_name
        updated = profile_manager.update_trailerprofile(profile.id, update)
        assert updated.search_youtube is False

    def test_a_full_update_that_sets_the_search_keeps_it(self):
        profile = profile_manager.create_trailerprofile(_profile_create())
        update = _profile_create("clip")
        update.customfilter.filter_name = profile.customfilter.filter_name
        update.search_youtube = True
        updated = profile_manager.update_trailerprofile(profile.id, update)
        assert updated.search_youtube is True

    def test_turning_the_search_on_again_sticks(self):
        profile = profile_manager.create_trailerprofile(_profile_create())
        profile_manager.update_trailerprofile_setting(
            profile.id, "video_type", "featurette"
        )
        updated = profile_manager.update_trailerprofile_setting(
            profile.id, "search_youtube", True
        )
        assert updated.search_youtube is True
        # A change between two non-trailer types leaves it alone.
        updated = profile_manager.update_trailerprofile_setting(
            profile.id, "video_type", "clip"
        )
        assert updated.search_youtube is True


class TestTheSearchSourceKeepsOneRowPerType:
    """Code review of Phase 9, finding 2: a search result takes the type
    of the profile that searched, and a featurette result does not
    remove the trailer result."""

    @staticmethod
    def _search(media_id: int, video_id: str, video_type: str):
        return MediaVideoCreate(
            media_id=media_id,
            video_id=video_id,
            source=VideoSource.SEARCH,
            video_type=video_type,
            sequence=0,
            name="",
            official=False,
        )

    def test_a_featurette_result_leaves_the_trailer_result_alone(
        self, media_id
    ):
        video_manager.replace_source_rows(
            media_id,
            VideoSource.SEARCH,
            [self._search(media_id, "s-trailer", "trailer")],
            video_type="trailer",
        )
        video_manager.replace_source_rows(
            media_id,
            VideoSource.SEARCH,
            [self._search(media_id, "s-feat", "featurette")],
            video_type="featurette",
        )
        rows = {v.video_id: v.video_type for v in video_manager.read_for_media(media_id)}
        assert rows == {"s-trailer": "trailer", "s-feat": "featurette"}
        assert [
            v.video_id
            for v in video_manager.read_candidates(
                media_id, video_type="featurette"
            )
        ] == ["s-feat"]

    def test_the_same_video_found_for_another_type_changes_its_row(
        self, media_id
    ):
        """(media_id, video_id) is unique. A featurette search that finds
        the video of an earlier trailer search must not raise."""
        video_manager.replace_source_rows(
            media_id,
            VideoSource.SEARCH,
            [self._search(media_id, "same", "trailer")],
            video_type="trailer",
        )
        added, updated, removed = video_manager.replace_source_rows(
            media_id,
            VideoSource.SEARCH,
            [self._search(media_id, "same", "featurette")],
            video_type="featurette",
        )
        assert (added, updated, removed) == (0, 1, 0)
        [row] = video_manager.read_for_media(media_id)
        assert row.video_type == "featurette"


class TestTheBulkReadCoversEverySource:
    """Code review of Phase 9, finding 5: the library-wide pass must see
    the same videos as the download task, which reads every source."""

    def test_arr_and_search_rows_are_read_too(self, media_id):
        video_manager.replace_source_rows(
            media_id,
            VideoSource.TMDB,
            [_video(media_id, "t1", "trailer")],
            video_type=None,
        )
        video_manager.replace_source_rows(
            media_id,
            VideoSource.ARR,
            [
                MediaVideoCreate(
                    media_id=media_id,
                    video_id="arr1",
                    source=VideoSource.ARR,
                    sequence=0,
                    name="",
                    official=False,
                )
            ],
        )
        video_manager.add_user_video(media_id, "u1", video_type="featurette")
        by_media = video_manager.read_candidates_by_media()
        assert {v.video_id for v in by_media[media_id]} == {"t1", "arr1", "u1"}
        assert [v.video_id for v in by_media[media_id]] == [
            v.video_id
            for v in video_manager.read_candidates(media_id, video_type=None)
        ]


class TestSearchYouTubeOnCreateAndWhenTurnedOff:
    """Code review of Phase 9, finding 10."""

    def test_a_new_featurette_profile_starts_without_the_search(self):
        profile = profile_manager.create_trailerprofile(
            _profile_create("featurette")
        )
        assert profile.search_youtube is False
        assert profile.always_search is False

    def test_a_new_trailer_profile_searches(self):
        profile = profile_manager.create_trailerprofile(_profile_create())
        assert profile.search_youtube is True

    def test_a_create_that_sets_the_search_keeps_it(self):
        create = _profile_create("clip")
        create.search_youtube = True
        profile = profile_manager.create_trailerprofile(create)
        assert profile.search_youtube is True

    def test_a_create_with_always_search_on_loses_both(self):
        create = _profile_create("featurette")
        create.always_search = True
        profile = profile_manager.create_trailerprofile(create)
        assert (profile.search_youtube, profile.always_search) == (False, False)

    def test_turning_the_search_off_turns_always_search_off(self):
        profile = profile_manager.create_trailerprofile(_profile_create())
        profile_manager.update_trailerprofile_setting(
            profile.id, "always_search", True
        )
        updated = profile_manager.update_trailerprofile_setting(
            profile.id, "search_youtube", False
        )
        assert updated.search_youtube is False
        assert updated.always_search is False

    def test_a_full_update_that_turns_the_search_off_does_too(self):
        profile = profile_manager.create_trailerprofile(_profile_create())
        profile_manager.update_trailerprofile_setting(
            profile.id, "always_search", True
        )
        update = _profile_create()
        update.customfilter.filter_name = profile.customfilter.filter_name
        update.search_youtube = False
        updated = profile_manager.update_trailerprofile(profile.id, update)
        assert updated.search_youtube is False
        assert updated.always_search is False


class TestTheRelabelIsPartOfTheProfileUpdate:
    """Code review of Phase 9, finding 14: one implementation, in the
    transaction of the profile update."""

    def test_the_download_manager_has_no_relabel_of_its_own(self):
        assert not hasattr(download_manager, "relabel_video_type_for_profile")

    def test_a_failed_update_relabels_nothing(self, media_id):
        profile = profile_manager.create_trailerprofile(_profile_create())
        download_manager.create(_download(media_id, profile.id, "h.mkv"))
        update = _profile_create("featurette")
        update.customfilter.filter_name = profile.customfilter.filter_name
        # An invalid combination: the validator raises after the relabel
        # ran in the session, and the rollback takes both back.
        update.file_format = "webm"
        update.audio_format = "aac"
        with pytest.raises(ValueError):
            profile_manager.update_trailerprofile(profile.id, update)
        assert profile_manager.get_trailerprofile(profile.id).video_type == "trailer"
        [row] = download_manager.read_by_profile_id(profile.id)
        assert row.video_type == "trailer"


class TestTheFolderNamesPerType:
    """The delete sweep for a removed media item removes the folders of
    the trailer profiles only (code review on #701, finding 1)."""

    def test_only_trailer_folders_for_the_sweep(self):
        profile_manager.create_trailerprofile(_profile_create())  # Trailers
        featurettes = _profile_create("featurette")
        featurettes.folder_name = "Bonus"
        profile_manager.create_trailerprofile(featurettes)
        tokened = _profile_create("clip")
        tokened.folder_name = "{video_type}"
        profile_manager.create_trailerprofile(tokened)

        every = profile_manager.get_trailer_folders()
        trailers = profile_manager.get_trailer_folders(video_type="trailer")
        assert {"Bonus", "Scenes"} <= every
        assert "Bonus" not in trailers and "Scenes" not in trailers
        assert "{video_type}" not in every


def _disabled_profile_create() -> TrailerProfileCreate:
    # Disabled, so the TMDB tests do not ask for its language.
    create = _profile_create()
    create.enabled = False
    return create


class TestLanguageIsStoredNormalized:
    """#787 re-review: an update stored ' EN ' as it was."""

    def test_a_setting_update(self):
        profile = profile_manager.create_trailerprofile(
            _disabled_profile_create()
        )
        profile_manager.update_trailerprofile_setting(
            profile.id, "language", " EN "
        )
        assert profile_manager.get_trailerprofile(profile.id).language == "en"

    def test_a_full_update(self):
        profile = profile_manager.create_trailerprofile(
            _disabled_profile_create()
        )
        update = _disabled_profile_create()
        update.language = " Original "
        profile_manager.update_trailerprofile(profile.id, update)
        assert (
            profile_manager.get_trailerprofile(profile.id).language
            == "original"
        )
