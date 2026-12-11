"""Add a trailer profile to the database."""

from sqlmodel import Session

from app_logger import ModuleLogger
from database.manager.trailerprofile.base import (
    convert_to_read_item,
    forget_series_tmdb_refresh,
)

# from database.models.customfilter import CustomFilter
# from database.models.filter import Filter
from database.models.trailerprofile import (
    TrailerProfile,
    TrailerProfileCreate,
    TrailerProfileRead,
)
from database.models.customfilter import FilterType
from database.models.video_type import is_trailer_type
from database.engine import write_session

logger = ModuleLogger("TrailerProfileManager")


@write_session
def create_trailerprofile(
    trailerprofile_create: TrailerProfileCreate,
    *,
    _session: Session = None,  # type: ignore
) -> TrailerProfileRead:
    """
    Create a new trailer profile.
    Args:
        trailerprofile_create (TrailerProfileCreate): TrailerProfileCreate model
        _session (Session, optional=None): A session to use for the \
            database connection. A new session is created if not provided.
    Returns:
        TrailerProfileRead: TrailerProfileRead object
    Raises:
        ValidationError: If the input data is not valid.
    """
    # The filter of a profile is always a profile filter. A request that
    # says HOME here skipped the profile-only checks: the download fields
    # and tags (#769 review).
    trailerprofile_create.customfilter.filter_type = FilterType.TRAILER
    # Create a db TrailerProfile object
    db_trailerprofile = TrailerProfile.model_validate(trailerprofile_create)
    # Only the v0.15.0 upgrade marks a profile for review. A copy of a
    # marked profile is a new profile that the person set up.
    db_trailerprofile.needs_review = False
    # Search YouTube starts off for a profile of another type than Trailer
    # (Phase 9, decision 5 as amended): a search finds trailers, and
    # nothing in a result says that a video is a featurette. It starts off
    # also for a profile with a video for each season: the search query of
    # the show finds the show trailer (Phase 10). A create that sets the
    # flag itself keeps its value. Always Search goes off with the search,
    # because it needs it.
    if (
        "search_youtube" not in trailerprofile_create.model_fields_set
        and db_trailerprofile.search_youtube
    ):
        reason = None
        if not is_trailer_type(db_trailerprofile.video_type):
            reason = "its Video Type is not Trailer"
        elif db_trailerprofile.per_season:
            reason = "it downloads a video for each season"
        if reason:
            db_trailerprofile.search_youtube = False
            db_trailerprofile.always_search = False
            logger.info(
                "Trailarr turned Search YouTube off for the new profile"
                f" '{trailerprofile_create.customfilter.filter_name}',"
                f" because {reason}. Turn it on to search."
            )
    # Save to database
    _session.add(db_trailerprofile)
    forget_series_tmdb_refresh(
        db_trailerprofile, was_active=False, _session=_session
    )
    _session.commit()
    _session.refresh(db_trailerprofile)
    logger.info(
        "Trailarr created the trailer profile"
        f" '{db_trailerprofile.customfilter.filter_name}'."
    )
    return convert_to_read_item(db_trailerprofile)
