"""Profile presets, export and import (Phase 10, step 8, decision 8).

- Every preset makes a valid movie profile and a valid series profile.
- An export has no ids, writes tag names, and carries a format number.
- An import of an export makes the same profile. It finds a tag by name,
  or creates it, and refuses a file it cannot read before it writes
  anything.
"""

import uuid
from unittest.mock import patch

import pytest

import database.manager.tag as tag_manager
import database.manager.trailerprofile as profile_manager
from database.models.customfilter import CustomFilterCreate, FilterType
from database.models.filter import FilterCondition, FilterCreate
from database.models.tag import TagCreate
from database.models.trailerprofile import TrailerProfile, TrailerProfileCreate
from exceptions import ProfileImportError
from services.profile_presets import PRESETS
from services.profile_transfer import (
    EXPORT_FORMAT,
    export_profile,
    import_profile,
)


def _unique(prefix: str) -> str:
    return f"{prefix} {uuid.uuid4().hex[:6]}"


def _profile_with_tag(tag_name: str, **kw):
    tag = tag_manager.create(TagCreate(name=tag_name))
    return profile_manager.create_trailerprofile(
        TrailerProfileCreate(
            customfilter=CustomFilterCreate(
                filter_name=_unique("Transfer"),
                filter_type=FilterType.TRAILER,
                filters=[
                    FilterCreate(
                        filter_by="tags",
                        filter_condition=FilterCondition.CONTAINS,
                        filter_value=str(tag.id),
                    ),
                    FilterCreate(
                        filter_by="txdb_id",
                        filter_condition=FilterCondition.EQUALS,
                        filter_value="phase10-transfer-scope",
                    ),
                ],
            ),
            **kw,
        )
    )


class TestPresets:
    @pytest.mark.parametrize("preset", PRESETS, ids=lambda p: p.key)
    @pytest.mark.parametrize("for_movies", [True, False])
    def test_each_preset_makes_a_valid_profile(self, preset, for_movies):
        create = TrailerProfileCreate(
            customfilter=CustomFilterCreate(
                filter_name=preset.name,
                filter_type=FilterType.TRAILER,
                filters=[],
            ),
            for_movies=for_movies,
            **preset.settings,
        )
        profile = TrailerProfile.model_validate(create)
        for name, value in preset.settings.items():
            assert getattr(profile, name) == value

    def test_the_keys_are_unique(self):
        assert len({p.key for p in PRESETS}) == len(PRESETS)


class TestExport:
    def test_an_export_has_no_ids_and_names_the_tag(self):
        tag_name = _unique("Anime")
        profile = _profile_with_tag(
            tag_name, for_movies=False, language="original"
        )
        export = export_profile(profile.id)

        assert export["format"] == EXPORT_FORMAT
        body = export["profile"]
        assert "id" not in body and "customfilter_id" not in body
        assert "needs_review" not in body
        assert body["for_movies"] is False
        assert body["language"] == "original"
        filters = body["customfilter"]["filters"]
        assert filters[0] == {
            "filter_by": "tags",
            "filter_condition": "CONTAINS",
            "filter_value": tag_name,
        }
        assert all("id" not in row for row in filters)


class TestImport:
    def test_an_export_imports_as_the_same_profile(self):
        profile = _profile_with_tag(
            _unique("Kids"), for_movies=False, per_season=True,
            search_youtube=False, video_resolution=720,
        )
        export = export_profile(profile.id)

        result = import_profile(export)

        new = result.profile
        assert new.id != profile.id
        assert result.created_tags == []
        assert result.ignored_fields == []
        skip = {"id", "customfilter_id", "customfilter"}
        assert new.model_dump(exclude=skip) == profile.model_dump(exclude=skip)
        # The tag is found by name, so the filter has the same tag id.
        assert [
            (f.filter_by, f.filter_value) for f in new.customfilter.filters
        ] == [
            (f.filter_by, f.filter_value) for f in profile.customfilter.filters
        ]

    def test_an_unknown_tag_is_created(self):
        export = export_profile(_profile_with_tag(_unique("Old")).id)
        new_name = _unique("From Another Trailarr")
        export["profile"]["customfilter"]["filters"][0]["filter_value"] = (
            new_name
        )

        result = import_profile(export)

        assert result.created_tags == [new_name]
        tag_ids = {t.name: t.id for t in tag_manager.read_all()}
        assert result.profile.customfilter.filters[0].filter_value == str(
            tag_ids[new_name]
        )

    def test_a_filter_id_from_the_other_trailarr_is_ignored(self):
        """#787 review: only the three fields of a filter come in."""
        profile = _profile_with_tag(_unique("Ids"))
        export = export_profile(profile.id)
        used_id = profile.customfilter.filters[0].id
        for row in export["profile"]["customfilter"]["filters"]:
            row["id"] = used_id
            row["customfilter_id"] = profile.customfilter.id

        result = import_profile(export)

        assert all(
            f.id != used_id for f in result.profile.customfilter.filters
        )

    def test_spaces_around_filter_by_still_translate_the_tag(self):
        tag_name = _unique("Spaced")
        export = export_profile(_profile_with_tag(tag_name).id)
        export["profile"]["customfilter"]["filters"][0]["filter_by"] = " tags "

        result = import_profile(export)

        tag_ids = {t.name: t.id for t in tag_manager.read_all()}
        first = result.profile.customfilter.filters[0]
        assert (first.filter_by, first.filter_value) == (
            "tags",
            str(tag_ids[tag_name]),
        )

    @pytest.mark.parametrize("data", [[], 5, "text", None])
    def test_json_that_is_not_an_object_is_refused(self, data):
        with pytest.raises(ProfileImportError):
            import_profile(data)

    def test_a_format_of_true_is_refused(self):
        export = export_profile(_profile_with_tag(_unique("Fmt")).id)
        export["format"] = True
        with pytest.raises(ProfileImportError):
            import_profile(export)

    def test_an_empty_tags_test_creates_no_tag(self):
        """#787 review: IS_EMPTY ignores the value, so a stale value must
        not create a tag."""
        export = export_profile(_profile_with_tag(_unique("Empty")).id)
        stale = _unique("Stale")
        row = export["profile"]["customfilter"]["filters"][0]
        row["filter_condition"] = "IS_EMPTY"
        row["filter_value"] = stale

        result = import_profile(export)

        assert result.created_tags == []
        assert stale not in {t.name for t in tag_manager.read_all()}
        first = result.profile.customfilter.filters[0]
        assert (first.filter_condition, first.filter_value) == (
            FilterCondition.IS_EMPTY,
            "",
        )

    def test_a_failed_import_removes_the_tags_it_created(self):
        export = export_profile(_profile_with_tag(_unique("Orphan")).id)
        new_name = _unique("Never Used")
        export["profile"]["customfilter"]["filters"][0]["filter_value"] = (
            new_name
        )
        with patch.object(
            profile_manager,
            "create_trailerprofile",
            side_effect=RuntimeError("disk full"),
        ):
            with pytest.raises(RuntimeError):
                import_profile(export)

        assert new_name not in {t.name for t in tag_manager.read_all()}

    def test_a_failed_second_tag_removes_the_first(self):
        """#787 re-review: the tags were created outside the rollback, so
        a failure on the second tag left the first one."""
        export = export_profile(_profile_with_tag(_unique("Two")).id)
        filters = export["profile"]["customfilter"]["filters"]
        first, second = _unique("First New"), _unique("Second New")
        filters[0]["filter_value"] = first
        filters.append({**filters[0], "filter_value": second})
        real_create = tag_manager.create

        def create(tag):
            if tag.name == second:
                raise RuntimeError("disk full")
            return real_create(tag)

        with (
            patch.object(tag_manager, "create", side_effect=create),
            pytest.raises(RuntimeError),
        ):
            import_profile(export)

        assert first not in {t.name for t in tag_manager.read_all()}

    def test_an_unknown_field_is_reported_not_refused(self):
        export = export_profile(_profile_with_tag(_unique("Extra")).id)
        export["profile"]["a_setting_of_a_later_version"] = True

        result = import_profile(export)

        assert result.ignored_fields == ["a_setting_of_a_later_version"]

    @pytest.mark.parametrize(
        "data, message",
        [
            ([], "not a profile export"),
            ({"format": 1}, "not a profile export"),
            ({"format": 99, "profile": {}}, "format 99"),
            ({"format": 1, "profile": {"enabled": True}}, "no profile filter"),
        ],
    )
    def test_a_file_it_cannot_read_is_refused(self, data, message):
        with pytest.raises(ProfileImportError, match=message):
            import_profile(data)

    def test_a_filter_on_a_deleted_tag_is_refused(self):
        export = export_profile(_profile_with_tag(_unique("Gone")).id)
        export["profile"]["customfilter"]["filters"][0]["filter_value"] = ""

        with pytest.raises(ProfileImportError, match="names no tag"):
            import_profile(export)

    def test_a_bad_setting_writes_no_profile_and_no_tag(self):
        export = export_profile(_profile_with_tag(_unique("Bad")).id)
        new_name = _unique("Never Created")
        body = export["profile"]
        body["customfilter"]["filters"][0]["filter_value"] = new_name
        body["for_movies"] = True
        body["per_season"] = True  # A movie profile cannot be per season.
        before = len(profile_manager.get_trailerprofiles())

        with pytest.raises(ProfileImportError, match="series profile"):
            import_profile(export)

        assert len(profile_manager.get_trailerprofiles()) == before
        assert new_name not in {t.name for t in tag_manager.read_all()}
