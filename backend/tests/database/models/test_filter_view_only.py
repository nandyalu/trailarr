"""Tests for the view-only field rule on filters (Phase 6).

Download fields are virtual fields evaluated from the media's download
rows. They are available to view filters only: a profile (TRAILER) filter
that matched on its own downloads would stop matching a media item the
moment it downloaded a trailer for it.

The rule is enforced backend-side (not just hidden in the UI), so raw API
calls are rejected too.
"""

import uuid

import pytest

import database.manager.customfilter as customfilter_manager
import database.manager.trailerprofile as trailerprofile_manager
from database.models.customfilter import (
    CustomFilterCreate,
    FilterType,
)
from database.models.filter import (
    VIEW_ONLY_COLS,
    FilterCondition,
    FilterCreate,
)
from database.models.trailerprofile import TrailerProfileCreate

VIEW_ONLY_SAMPLES = [
    ("has_downloads", FilterCondition.EQUALS, "true"),
    ("download_count", FilterCondition.GREATER_THAN, "1"),
    ("download_profile", FilterCondition.EQUALS, "2"),
    ("download_resolution", FilterCondition.LESS_THAN, "1080"),
    ("download_video_type", FilterCondition.EQUALS, "featurette"),
    ("download_added_at", FilterCondition.IN_THE_LAST, "7"),
    ("download_file_missing", FilterCondition.EQUALS, "true"),
    ("has_unknown_profile_download", FilterCondition.EQUALS, "true"),
    ("has_videos", FilterCondition.EQUALS, "true"),
]


def _name(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _filter(field: str, condition: FilterCondition, value: str):
    return FilterCreate(
        filter_by=field, filter_condition=condition, filter_value=value
    )


# Profiles live in the shared test database, and the download-attribution
# tests attribute downloads to ANY matching profile. Every profile created
# here carries this filter so it matches no media in other tests.
_SCOPE_FILTER = ("txdb_id", FilterCondition.EQUALS, "phase6-view-only-scope")


def _profile_create(filters: list) -> TrailerProfileCreate:
    return TrailerProfileCreate(
        customfilter=CustomFilterCreate(
            filter_name=_name("Profile"),
            filter_type=FilterType.TRAILER,
            filters=[_filter(*_SCOPE_FILTER), *filters],
        )
    )


class TestViewOnlyFieldsRejectedOnProfiles:

    @pytest.mark.parametrize(
        "field,condition,value",
        VIEW_ONLY_SAMPLES,
        ids=[f[0] for f in VIEW_ONLY_SAMPLES],
    )
    def test_profile_create_rejects_field(self, field, condition, value):
        with pytest.raises(ValueError) as exc:
            trailerprofile_manager.create_trailerprofile(
                _profile_create([_filter(field, condition, value)])
            )
        assert field in str(exc.value)
        # The message says the removal is intentional and points users at
        # the view-filter download fields as the replacement.
        assert "removed from Trailer Profiles" in str(exc.value)
        assert "view filter" in str(exc.value)

    def test_error_names_every_offending_field(self):
        with pytest.raises(ValueError) as exc:
            trailerprofile_manager.create_trailerprofile(
                _profile_create(
                    [
                        _filter("download_count", FilterCondition.EQUALS, "1"),
                        _filter(
                            "download_resolution",
                            FilterCondition.EQUALS,
                            "1080",
                        ),
                    ]
                )
            )
        assert "download_count" in str(exc.value)
        assert "download_resolution" in str(exc.value)

    def test_direct_customfilter_create_rejects_field(self):
        """The raw customfilters API creates TRAILER filters through
        customfilter_manager.create_customfilter, which empties the
        filters list before CustomFilter.model_validate runs — so the
        create path needs (and has) its own explicit check."""
        with pytest.raises(ValueError) as exc:
            customfilter_manager.create_customfilter(
                CustomFilterCreate(
                    filter_name=_name("BadProfile"),
                    filter_type=FilterType.TRAILER,
                    filters=[
                        _filter(*_SCOPE_FILTER),
                        _filter("download_count", FilterCondition.EQUALS, "1"),
                    ],
                )
            )
        assert "download_count" in str(exc.value)

    def test_profile_update_rejects_field(self):
        profile = trailerprofile_manager.create_trailerprofile(
            _profile_create(
                [_filter("arr_monitored", FilterCondition.EQUALS, "true")]
            )
        )
        create = TrailerProfileCreate.model_validate(
            profile.model_dump()
            | {
                "customfilter": profile.customfilter.model_dump()
                | {
                    "filters": [
                        _filter(
                            "download_count", FilterCondition.EQUALS, "1"
                        ).model_dump()
                    ]
                }
            }
        )
        with pytest.raises(ValueError) as exc:
            trailerprofile_manager.update_trailerprofile(profile.id, create)
        assert "download_count" in str(exc.value)

    def test_profile_accepts_regular_fields(self):
        profile = trailerprofile_manager.create_trailerprofile(
            _profile_create(
                [
                    _filter("arr_monitored", FilterCondition.EQUALS, "true"),
                    _filter("year", FilterCondition.GREATER_THAN, "2000"),
                ]
            )
        )
        fields = {f.filter_by for f in profile.customfilter.filters}
        assert {"arr_monitored", "year"} <= fields

    def test_profile_still_accepts_has_file(self):
        """has_file/has_folder predate this rule and stay available to
        profiles — they describe the media folder, not profile output."""
        profile = trailerprofile_manager.create_trailerprofile(
            _profile_create(
                [_filter("has_file", FilterCondition.CONTAINS, "trailer")]
            )
        )
        fields = {f.filter_by for f in profile.customfilter.filters}
        assert "has_file" in fields


class TestViewFiltersAcceptViewOnlyFields:

    @pytest.mark.parametrize(
        "field,condition,value",
        VIEW_ONLY_SAMPLES,
        ids=[f[0] for f in VIEW_ONLY_SAMPLES],
    )
    def test_view_filter_accepts_field(self, field, condition, value):
        created = customfilter_manager.create_customfilter(
            CustomFilterCreate(
                filter_name=_name("View"),
                filter_type=FilterType.HOME,
                filters=[_filter(field, condition, value)],
            )
        )
        assert created.filters[0].filter_by == field

    def test_switching_a_view_filter_to_a_profile_type_is_rejected(self):
        created = customfilter_manager.create_customfilter(
            CustomFilterCreate(
                filter_name=_name("View"),
                filter_type=FilterType.HOME,
                filters=[
                    _filter("download_count", FilterCondition.EQUALS, "1")
                ],
            )
        )
        update = CustomFilterCreate(
            id=created.id,
            filter_name=created.filter_name,
            filter_type=FilterType.TRAILER,
            filters=[_filter("download_count", FilterCondition.EQUALS, "1")],
        )
        with pytest.raises(ValueError) as exc:
            customfilter_manager.update_customfilter(created.id, update)
        assert "download_count" in str(exc.value)


def test_every_view_only_field_has_a_sample():
    """Keeps this test honest when a new view-only field is added."""
    assert {f[0] for f in VIEW_ONLY_SAMPLES} == VIEW_ONLY_COLS


class TestAProfileFilterIsAlwaysAProfileFilter:
    """#769 review: a profile whose filter said HOME skipped the
    profile-only checks on create, and kept that on update."""

    @pytest.mark.parametrize(
        "field,condition,value",
        [
            ("download_count", FilterCondition.GREATER_THAN, "1"),
            ("is_movie", FilterCondition.EQUALS, "true"),
        ],
    )
    def test_a_home_type_does_not_skip_the_check_on_create(
        self, field, condition, value
    ):
        create = _profile_create([_filter(field, condition, value)])
        create.customfilter.filter_type = FilterType.HOME
        with pytest.raises(ValueError):
            trailerprofile_manager.create_trailerprofile(create)

    def test_a_home_type_does_not_skip_the_check_on_update(self):
        profile = trailerprofile_manager.create_trailerprofile(
            _profile_create(
                [_filter("arr_monitored", FilterCondition.EQUALS, "true")]
            )
        )
        create = TrailerProfileCreate.model_validate(
            profile.model_dump()
            | {
                "customfilter": profile.customfilter.model_dump()
                | {
                    "filter_type": FilterType.HOME,
                    "filters": [
                        _filter(
                            "is_movie", FilterCondition.EQUALS, "true"
                        ).model_dump()
                    ],
                }
            }
        )
        with pytest.raises(ValueError, match="is_movie"):
            trailerprofile_manager.update_trailerprofile(profile.id, create)

    def test_a_created_profile_is_stored_as_a_profile_filter(self):
        create = _profile_create(
            [_filter("arr_monitored", FilterCondition.EQUALS, "true")]
        )
        create.customfilter.filter_type = FilterType.HOME
        profile = trailerprofile_manager.create_trailerprofile(create)
        assert profile.customfilter.filter_type == FilterType.TRAILER

    def test_the_customfilters_endpoint_cannot_make_it_a_view_filter(self):
        """#769 review: PUT /customfilters/{id} changed a profile's filter
        to HOME, and then accepted fields that a profile cannot use."""
        profile = trailerprofile_manager.create_trailerprofile(
            _profile_create(
                [_filter("arr_monitored", FilterCondition.EQUALS, "true")]
            )
        )
        update = CustomFilterCreate.model_validate(
            profile.customfilter.model_dump()
            | {
                "filter_type": FilterType.HOME,
                "filters": [
                    _filter(
                        "is_movie", FilterCondition.EQUALS, "true"
                    ).model_dump()
                ],
            }
        )
        with pytest.raises(ValueError, match="is_movie"):
            customfilter_manager.update_customfilter(
                profile.customfilter.id, update
            )


class TestIsMovieIsAViewFieldOnly:
    """Phase 10: the kind of a profile (`for_movies`) replaced the
    `is_movie` condition in a profile filter. A view keeps it."""

    def test_a_profile_filter_rejects_is_movie(self):
        with pytest.raises(ValueError) as exc:
            trailerprofile_manager.create_trailerprofile(
                _profile_create(
                    [_filter("is_movie", FilterCondition.EQUALS, "true")]
                )
            )
        assert "Movies or Series" in str(exc.value)

    def test_a_view_filter_accepts_is_movie(self):
        created = customfilter_manager.create_customfilter(
            CustomFilterCreate(
                filter_name=_name("View"),
                filter_type=FilterType.HOME,
                filters=[_filter("is_movie", FilterCondition.EQUALS, "true")],
            )
        )
        assert created.filters[0].filter_by == "is_movie"
