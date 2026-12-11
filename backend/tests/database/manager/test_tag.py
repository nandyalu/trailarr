"""Tags on media items (#491, plans/track-tags.md Stage 1).

Tags are user-owned state. These tests use real rows, because the cascade
rules and the case rule live in the database.
"""

from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlmodel import Session

import database.manager.media as media_manager
import database.manager.tag as tag_manager
from api.v1.media import batch_update_media
from api.v1.models import BatchUpdate
from database.engine import write_session
from database.models.connection import ArrType, Connection
from database.models.customfilter import CustomFilterCreate, FilterType
from database.models.filter import FilterCondition, FilterCreate
from database.models.media import MediaCreate
from database.models.tag import TagCreate
from database.manager.customfilter import create_customfilter as customfilter_create
from exceptions import ItemExistsError, ItemNotFoundError


def _name(prefix: str = "Tag") -> str:
    """A unique name: the test database is shared by the whole session."""
    return f"{prefix} {uuid4().hex[:8]}"


@write_session
def _make_connection(*, _session: Session = None) -> Connection:  # type: ignore
    conn = Connection(
        name=_name("Tags Test Connection"),
        arr_type=ArrType.RADARR,
        url="http://localhost:7878",
        api_key="test_key",
        monitor_new_media=False,
    )
    _session.add(conn)
    _session.commit()
    _session.refresh(conn)
    return conn


_ARR_ID = iter(range(880_000, 990_000))


def _media(conn_id: int) -> int:
    arr_id = next(_ARR_ID)
    media = media_manager.create(
        MediaCreate(
            connection_id=conn_id,
            arr_id=arr_id,
            is_movie=True,
            title=f"Tagged {arr_id}",
            txdb_id=f"tag-{arr_id}",
        )
    )
    return media.id


def _tag_ids_by_media() -> dict[int, str | None]:
    return {row["id"]: row["tag_ids"] for row in media_manager.read_all_raw()}


class TestNames:
    def test_a_name_is_trimmed_and_its_spaces_collapsed(self):
        base = _name()
        tag = tag_manager.create(TagCreate(name=f"  {base}   reviewed  "))
        assert tag.name == f"{base} reviewed"

    def test_two_names_that_differ_only_in_case_are_one_tag(self):
        """W5: decide at creation, so there are never two 'reviewed'."""
        base = _name("Reviewed")
        tag_manager.create(TagCreate(name=base))
        with pytest.raises(ItemExistsError, match=f"'{base}' exists"):
            tag_manager.create(TagCreate(name=base.upper()))
        with pytest.raises(ItemExistsError):
            tag_manager.create(TagCreate(name=f" {base.lower()} "))

    def test_non_ascii_names_follow_the_same_case_rule(self):
        """#769 review: SQLite NOCASE folds only ASCII, so 'Été' and 'été'
        were two tags while the dialogs treated them as one."""
        base = uuid4().hex[:8]
        tag_manager.create(TagCreate(name=f"Été {base}"))
        with pytest.raises(ItemExistsError, match=f"'Été {base}' exists"):
            tag_manager.create(TagCreate(name=f"été {base}"))

    @pytest.mark.parametrize("bad", [None, 123, [], {}])
    def test_a_name_that_is_not_text_is_refused(self, bad):
        """#769 review: `{"name": null}` made a tag named 'None'."""
        with pytest.raises(ValidationError):
            TagCreate(name=bad)

    @pytest.mark.parametrize("bad", ["", "   ", "x" * 51])
    def test_an_empty_or_long_name_is_refused(self, bad):
        with pytest.raises(ValidationError):
            TagCreate(name=bad)

    def test_a_tag_can_change_the_case_of_its_own_name(self):
        tag = tag_manager.create(TagCreate(name=_name("lower")))
        renamed = tag_manager.rename(tag.id, TagCreate(name=tag.name.upper()))
        assert renamed.name == tag.name.upper()

    def test_a_rename_to_the_name_of_another_tag_is_refused(self):
        first = tag_manager.create(TagCreate(name=_name()))
        second = tag_manager.create(TagCreate(name=_name()))
        with pytest.raises(ItemExistsError):
            tag_manager.rename(second.id, TagCreate(name=first.name.lower()))


class TestTaggingMedia:
    def test_tag_and_untag_and_the_raw_list(self):
        conn = _make_connection()
        a, b = _media(conn.id), _media(conn.id)
        tag = tag_manager.create(TagCreate(name=_name()))

        assert tag_manager.add_to_media(tag.id, [a, b]) == 2
        # Tagging again changes nothing.
        assert tag_manager.add_to_media(tag.id, [a]) == 0
        assert tag_manager.read(tag.id).media_count == 2
        assert _tag_ids_by_media()[a] == str(tag.id)

        assert tag_manager.remove_from_media(tag.id, [a]) == 1
        raw = _tag_ids_by_media()
        assert raw[a] is None
        assert raw[b] == str(tag.id)

    def test_an_item_with_two_tags_lists_both(self):
        conn = _make_connection()
        a = _media(conn.id)
        t1 = tag_manager.create(TagCreate(name=_name()))
        t2 = tag_manager.create(TagCreate(name=_name()))
        tag_manager.add_to_media(t1.id, [a])
        tag_manager.add_to_media(t2.id, [a])
        ids = {int(i) for i in str(_tag_ids_by_media()[a]).split(",")}
        assert ids == {t1.id, t2.id}

    def test_the_bulk_read_matches_the_read_of_one_item(self):
        """#787 review: a library pass reads every tag link once."""
        conn = _make_connection()
        a = _media(conn.id)
        b = _media(conn.id)
        t1 = tag_manager.create(TagCreate(name=_name()))
        t2 = tag_manager.create(TagCreate(name=_name()))
        tag_manager.add_to_media(t1.id, [a, b])
        tag_manager.add_to_media(t2.id, [a])
        by_media = tag_manager.read_ids_by_media()
        assert by_media[a] == tag_manager.read_ids_for_media(a) == {
            t1.id,
            t2.id,
        }
        assert by_media[b] == {t1.id}

    def test_an_id_that_is_not_a_media_item_is_left_out(self):
        conn = _make_connection()
        a = _media(conn.id)
        tag = tag_manager.create(TagCreate(name=_name()))
        assert tag_manager.add_to_media(tag.id, [a, 999_999_999]) == 1

    def test_a_large_selection_is_one_call(self):
        """W2: 3,000 ids in one request. One JSON parameter holds them, so
        the SQLite limit on bound parameters does not apply."""
        conn = _make_connection()
        a = _media(conn.id)
        tag = tag_manager.create(TagCreate(name=_name()))
        ids = [a] + list(range(2_000_000, 2_003_000))
        assert tag_manager.add_to_media(tag.id, ids) == 1
        assert tag_manager.remove_from_media(tag.id, ids) == 1

    def test_an_unknown_tag_is_an_error(self):
        with pytest.raises(ItemNotFoundError):
            tag_manager.add_to_media(999_999_999, [1])


class TestDeleting:
    def test_a_deleted_tag_id_is_never_given_to_a_new_tag(self):
        """#769 review: SQLite reused the highest id after a delete, so a
        saved filter for the deleted tag matched the new tag (W1)."""
        first = tag_manager.create(TagCreate(name=_name()))
        last = tag_manager.create(TagCreate(name=_name()))
        tag_manager.delete_tag(last.id)
        new = tag_manager.create(TagCreate(name=_name()))
        assert new.id > last.id > first.id

    def test_deleting_a_tag_takes_it_off_its_items(self):
        conn = _make_connection()
        a = _media(conn.id)
        tag = tag_manager.create(TagCreate(name=_name()))
        tag_manager.add_to_media(tag.id, [a])

        deleted = tag_manager.delete_tag(tag.id)

        assert deleted.media_count == 1
        assert _tag_ids_by_media()[a] is None
        with pytest.raises(ItemNotFoundError):
            tag_manager.read(tag.id)

    def test_deleting_a_media_item_keeps_the_tag(self):
        """W4: the media_tag rows go with the item, the tag stays."""
        conn = _make_connection()
        a, b = _media(conn.id), _media(conn.id)
        tag = tag_manager.create(TagCreate(name=_name()))
        tag_manager.add_to_media(tag.id, [a, b])

        media_manager.delete_except(conn.id, [b])

        assert tag_manager.read(tag.id).media_count == 1

    def test_the_list_is_by_name_with_counts(self):
        conn = _make_connection()
        a = _media(conn.id)
        base = uuid4().hex[:8]
        zeta = tag_manager.create(TagCreate(name=f"zeta {base}"))
        alpha = tag_manager.create(TagCreate(name=f"Alpha {base}"))
        tag_manager.add_to_media(alpha.id, [a])

        listed = [t for t in tag_manager.read_all() if base in t.name]

        assert [t.name for t in listed] == [alpha.name, zeta.name]
        assert [t.media_count for t in listed] == [1, 0]


class TestTheTagsFilter:
    def _view(self, filter_type: FilterType, **kw) -> CustomFilterCreate:
        return CustomFilterCreate(
            filter_type=filter_type,
            filter_name=_name("View"),
            filters=[FilterCreate(filter_by="tags", **kw)],
        )

    def test_a_view_can_filter_on_a_tag(self):
        created = customfilter_create(
            self._view(
                FilterType.HOME,
                filter_condition=FilterCondition.CONTAINS,
                filter_value="3",
            )
        )
        assert created.filters[0].filter_by == "tags"

    def test_a_view_can_filter_on_no_tags(self):
        customfilter_create(
            self._view(
                FilterType.MOVIES,
                filter_condition=FilterCondition.IS_EMPTY,
                filter_value="",
            )
        )

    @pytest.mark.parametrize(
        "condition, value",
        [
            (FilterCondition.CONTAINS, "reviewed"),
            (FilterCondition.CONTAINS, "0"),
            # #769 review: int() takes these, but the frontend compares
            # the text with the id, so only the plain form is valid.
            (FilterCondition.CONTAINS, "1_0"),
            (FilterCondition.CONTAINS, "01"),
            (FilterCondition.CONTAINS, " 1 "),
            (FilterCondition.CONTAINS, "+1"),
            (FilterCondition.STARTS_WITH, "3"),
        ],
    )
    def test_a_bad_condition_or_value_is_refused(self, condition, value):
        with pytest.raises(Exception, match="tags"):
            customfilter_create(
                self._view(
                    FilterType.HOME,
                    filter_condition=condition,
                    filter_value=value,
                )
            )

    def test_a_profile_can_filter_on_tags(self):
        """Stage 2 (v0.15.0): a tag is input from the user, not an output
        of the download engine, so a profile filter may use it."""
        created = customfilter_create(
            self._view(
                FilterType.TRAILER,
                filter_condition=FilterCondition.CONTAINS,
                filter_value="3",
            )
        )
        assert created.filters[0].filter_by == "tags"


class TestTheBatchActions:
    @pytest.mark.asyncio
    async def test_tag_and_untag_a_selection(self):
        conn = _make_connection()
        a, b = _media(conn.id), _media(conn.id)
        tag = tag_manager.create(TagCreate(name=_name()))
        with patch(
            "api.v1.media.websockets.ws_manager.broadcast", new=AsyncMock()
        ) as broadcast:
            await batch_update_media(
                BatchUpdate(media_ids=[a, b], action="tag", tag_id=tag.id)
            )
            await batch_update_media(
                BatchUpdate(media_ids=[a], action="untag", tag_id=tag.id)
            )

        messages = [c.args[0] for c in broadcast.await_args_list]
        assert messages == [
            f"Trailarr put the tag '{tag.name}' on 2 media items.",
            f"Trailarr took the tag '{tag.name}' off 1 media item.",
        ]
        assert tag_manager.read(tag.id).media_count == 1

    @pytest.mark.asyncio
    async def test_a_tag_action_needs_a_tag(self):
        with patch(
            "api.v1.media.websockets.ws_manager.broadcast", new=AsyncMock()
        ) as broadcast:
            await batch_update_media(BatchUpdate(media_ids=[1], action="tag"))
        assert broadcast.await_args_list[0].args == (
            "No tag ID provided!",
            "Error",
        )


class TestAProfileFilteredOnATag:
    """Tags Stage 2 exit criteria: a profile restricted to a tag matches
    exactly the tagged media, and the pending matrix shows why it skips
    the rest. Removing the tag stops the match and deletes nothing
    (Tags wargame W6)."""

    def test_the_profile_follows_the_tag(self):
        from database.manager.trailerprofile import create_trailerprofile
        from database.models.trailerprofile import TrailerProfileCreate
        from services.profiles import find_matching_profiles
        from services.trailers.trailers.pending import compute_media_pending

        conn = _make_connection()
        tagged, untagged = _media(conn.id), _media(conn.id)
        tag = tag_manager.create(TagCreate(name=_name()))
        tag_manager.add_to_media(tag.id, [tagged])
        profile = create_trailerprofile(
            TrailerProfileCreate(
                for_movies=True,
                per_season=False,
                customfilter=CustomFilterCreate(
                    filter_name=_name("Tagged Profile"),
                    filter_type=FilterType.TRAILER,
                    filters=[
                        FilterCreate(
                            filter_by="tags",
                            filter_condition=FilterCondition.CONTAINS,
                            filter_value=str(tag.id),
                        )
                    ],
                ),
            )
        )

        def matches(media_id: int) -> bool:
            media = media_manager.read(media_id)
            return bool(find_matching_profiles(media, [profile]))

        assert matches(tagged)
        assert not matches(untagged)
        rows = compute_media_pending(media_manager.read(untagged), [profile])
        assert [r.matches for r in rows.profiles] == [False]

        tag_manager.remove_from_media(tag.id, [tagged])
        assert not matches(tagged)
