"""Phase 10: a batch download from a mixed selection takes only the items
of the kind of the profile, and a single download of the other kind is
refused."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from exceptions import ProfileKindError
from tasks import download_trailers


def _profile(for_movies: bool) -> SimpleNamespace:
    return SimpleNamespace(
        id=1,
        for_movies=for_movies,
        per_season=False,
        video_type="trailer",
        custom_folder="/trailers",
        customfilter=SimpleNamespace(filter_name="Movie Trailers"),
    )


def _media(media_id: int, is_movie: bool) -> SimpleNamespace:
    return SimpleNamespace(
        id=media_id,
        title=f"Item {media_id}",
        is_movie=is_movie,
        downloads=[],
        folder_path=f"/media/{media_id}",
    )


def test_a_batch_skips_the_items_of_the_other_kind():
    items = {1: _media(1, True), 2: _media(2, False), 3: _media(3, True)}
    with (
        patch.object(
            download_trailers.trailerprofile,
            "get_trailerprofile",
            return_value=_profile(for_movies=True),
        ),
        patch.object(
            download_trailers.media_manager, "read", side_effect=items.get
        ),
        patch.object(
            download_trailers,
            "app_settings",
            SimpleNamespace(wait_for_media=False, create_missing_folders=False),
        ),
        patch.object(download_trailers.scheduler, "add_task") as add_task,
    ):
        download_trailers.batch_download_trailers(1, [1, 2, 3])
    media_list, _ = add_task.call_args.kwargs["args"]
    assert [m.id for m in media_list] == [1, 3]


def test_a_single_download_of_the_other_kind_is_refused():
    with (
        patch.object(
            download_trailers.media_manager,
            "read",
            return_value=_media(2, False),
        ),
        patch.object(
            download_trailers.trailerprofile,
            "get_trailerprofile",
            return_value=_profile(for_movies=True),
        ),
        patch.object(download_trailers.scheduler, "add_task") as add_task,
    ):
        with pytest.raises(ProfileKindError):
            download_trailers.download_trailer_by_id(2, 1)
    add_task.assert_not_called()
