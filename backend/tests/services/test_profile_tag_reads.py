"""Tag reads of profile matching (#787 review, finding 20).

A tags filter read the tags of a media item once for each profile, so a
library pass with two tag profiles ran two queries for each item.
"""

from types import SimpleNamespace
from unittest.mock import patch

from database.models.filter import FilterCondition
from services import profiles as profiles_service


def _tag_profile(profile_id: int, tag_id: int):
    return SimpleNamespace(
        id=profile_id,
        priority=profile_id,
        for_movies=True,
        customfilter=SimpleNamespace(
            filters=[
                SimpleNamespace(
                    filter_by="tags",
                    filter_condition=FilterCondition.CONTAINS,
                    filter_value=str(tag_id),
                )
            ]
        ),
    )


MEDIA = SimpleNamespace(id=5, is_movie=True)


def test_the_tags_of_an_item_are_read_once_for_all_profiles():
    profiles = [_tag_profile(1, 10), _tag_profile(2, 20)]
    with patch.object(
        profiles_service.tag_manager, "read_ids_for_media", return_value={20}
    ) as read:
        matching = profiles_service.find_matching_profiles(MEDIA, profiles)
    read.assert_called_once_with(5)
    assert [p.id for p in matching] == [2]


def test_preloaded_tags_read_nothing():
    profiles = [_tag_profile(1, 10)]
    with patch.object(
        profiles_service.tag_manager, "read_ids_for_media"
    ) as read:
        matching = profiles_service.find_matching_profiles(
            MEDIA, profiles, tags_by_media={5: {10}}
        )
    read.assert_not_called()
    assert [p.id for p in matching] == [1]


def test_no_tag_profile_reads_no_tags():
    assert profiles_service.read_tags_if_needed([]) is None
