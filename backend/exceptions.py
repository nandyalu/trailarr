"""The exceptions Trailarr raises.

The message of one of these is written for the user, and the API returns it
in the response. An exception from anywhere else is logged and answered with
a generic line. See api/v1/errors.py.
"""

class ConnectionTimeoutError(Exception):
    """Raised when a connection times out"""

    pass


class ConversionFailedError(Exception):
    """Raised when a video conversion fails"""

    def __init__(self, message: str, output: str | None = None):
        super().__init__(message)
        if output:
            self.add_note(output)


class DownloadFailedError(Exception):
    """Raised when a video download fails.

    `video_id` is the video that the failed attempt used, when one was
    chosen. The download task records it with the attempt, so the resolver
    puts that video last on the next run.
    """

    def __init__(
        self,
        message: str,
        output: str | None = None,
        *,
        video_id: str | None = None,
    ):
        super().__init__(message)
        self.video_id = video_id
        if output:
            self.add_note(output)


class FileMoveFailedError(Exception):
    """Raised when a file move operation fails"""

    pass


class FolderPathEmptyError(Exception):
    """Raised when a folder path is empty or invalid"""

    pass


class FolderNotFoundError(Exception):
    """Raised when a folder is not found"""

    def __init__(self, folder_path: str) -> None:
        message = f"Folder not found in the system: {folder_path}"
        super().__init__(message)

    pass


class InvalidResponseError(Exception):
    """Raised when a connection returns an invalid response"""

    pass


class ItemExistsError(Exception):
    """Raised when an Item already exists in the database"""

    pass


class VideoListedByTmdbError(ItemExistsError):
    """Raised when the user adds a video that TMDB lists for the media item.

    Trailarr keeps the TMDB row. A USER row would hide that TMDB lists the
    video, and the TMDB badge of its download would go away.
    """

    def __init__(self, video_id: str) -> None:
        super().__init__(
            f"TMDB lists the video '{video_id}' for this item already."
            " Download it from the Known videos list."
        )


class ItemNotFoundError(Exception):
    """Raised when an Item is not found in the database"""

    def __init__(self, model_name: str, id: int) -> None:
        message = f"{model_name} with id {id} not found"
        super().__init__(message)

    pass


class ProfileKindError(ValueError):
    """Raised when a person picks a movie profile for a series, or a
    series profile for a movie (Phase 10)."""

    pass


class ProfileSeasonError(ValueError):
    """Raised when the season of a manual download does not suit the
    profile: a per-season profile needs a season of the show, and any
    other profile takes none (Phase 10)."""

    pass


class StopEventSetError(Exception):
    """Raised when a stop event is set during a long-running operation"""

    pass


class ProfileImportError(ValueError):
    """Raised when a profile export cannot be imported: the file is not
    an export of Trailarr, its format is not known, or a setting in it is
    not valid (Phase 10)."""

    pass
