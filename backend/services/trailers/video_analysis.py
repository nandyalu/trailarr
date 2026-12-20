"""Ask ffprobe what is inside a video file.

The answer says whether a download is a usable trailer: it has video, it
has audio, and its length is inside the range the profile asks for. The
module also finds and cuts silence at the end of a video, and the green
"approved for all audiences" card at the start.

ffprobe and ffmpeg run through ``quiv.run_subprocess`` with a timeout.
Inside a scheduler job a stop terminates the child at once and raises
``JobCancelledError``, which every function here lets propagate.
"""

from datetime import datetime, timezone
from pathlib import Path
import re
import subprocess
import json
import tempfile
from typing import Any

import quiv
from PIL import Image, ImageChops, ImageFilter, ImageStat
from pydantic import BaseModel

from app_logger import ModuleLogger
from config.settings import app_settings
from services.trailers.trailers.utils import extract_youtube_id

logger = ModuleLogger("VideoAnalysis")

FFPROBE_TIMEOUT = 60  # seconds; ffprobe reads only the headers
FFMPEG_TIMEOUT = 600  # seconds; silence detection reads the whole file


class StreamInfo(BaseModel):

    index: int
    codec_type: str
    codec_name: str
    coded_height: int = 0
    coded_width: int = 0
    audio_channels: int = 0
    sample_rate: int = 0
    language: str = ""
    duration: str = ""


class VideoInfo(BaseModel):

    name: str
    file_path: str
    format_name: str
    duration_seconds: int = 0
    duration: str = "0:00:00"
    size: int = 0
    bitrate: str = "0 bps"
    streams: list[StreamInfo]
    youtube_id: str | None = None
    youtube_channel: str = "unknownchannel"
    # The title that yt-dlp writes into the file when the profile embeds
    # metadata: the YouTube title of the video. Empty when the file has none.
    title: str = ""
    created_at: datetime
    updated_at: datetime


def convert_duration(duration_seconds: str) -> str:
    duration = int(float(duration_seconds))
    hours, remainder = divmod(duration, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours}:{minutes:02}:{seconds:02}"


def convert_bitrate(bit_rate: str) -> str:
    # Convert to human readable format
    value = int(bit_rate)
    _rate = 1000 * 1000 * 1000  # 1 Gbps
    if value > _rate:
        return f"{value / _rate:.2f} Gbps"
    _rate = 1000 * 1000  # 1 Mbps
    if value > _rate:
        return f"{value / _rate:.2f} Mbps"
    _rate = 1000  # 1 Kbps
    if value > _rate:
        return f"{value / _rate:.2f} kbps"
    return f"{value} bps"


def get_media_info(file_path: str) -> VideoInfo | None:
    """
    Get media information using ffprobe. \n
    Args:
        file_path (str): Path to the media file. \n
    Returns:
        VideoInfo|None: VideoInfo object if successful, None otherwise.
    """
    entries_required = (
        "format=format_name,duration,size,bit_rate :"
        " format_tags=comment,purl,artist,description,synopsis,YouTube,youtube_id,creation_time,title"
        " : stream=index,codec_type,codec_name,coded_height,coded_width,channels,sample_rate"
        " : stream_tags=language,duration,name"
    )
    ffprobe_cmd = [
        app_settings.ffprobe_path,
        "-v",
        "error",
        "-show_entries",
        entries_required,
        "-of",
        "json",
        file_path,
    ]
    try:
        logger.debug(f"Running media analysis for: {file_path}")
        # Run ffprobe command to get media info
        result = quiv.run_subprocess(
            ffprobe_cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
            timeout=FFPROBE_TIMEOUT,
        )
        # Return None if command failed
        if result.returncode != 0:
            logger.error(f"ffprobe reported an error: {result.stderr}")
            return None

        # If command ran successfully, parse the output
        info = json.loads(result.stdout)
        format: dict[str, Any] = info.get("format", {})
        format_tags: dict[str, str] = format.get("tags", {})

        # Extract YouTube ID from format tags
        youtube_id = None
        youtube_channel = "unknownchannel"
        title = ""
        for tag_key, tag_value in format_tags.items():
            if tag_key.lower().strip() == "title":
                # A title is not a place to look for the YouTube id: a
                # title of 11 letters reads as one.
                title = (tag_value or "").strip()
                continue
            if tag_key.lower().strip() == "artist":
                youtube_channel = tag_value or "unknownchannel"
                continue
            if not youtube_id:
                youtube_id = extract_youtube_id(tag_value)

        # Get file timestamps
        file_path_obj = Path(file_path)
        file_stat = file_path_obj.stat()
        created_at = datetime.fromtimestamp(
            file_stat.st_mtime, tz=timezone.utc
        ) or datetime.now(timezone.utc)
        updated_at = datetime.fromtimestamp(
            file_stat.st_ctime, tz=timezone.utc
        ) or datetime.now(timezone.utc)

        # Create VideoInfo object
        video_info = VideoInfo(
            name=file_path_obj.name,
            file_path=str(file_path_obj),
            format_name=file_path_obj.suffix.lower().strip("."),
            duration_seconds=int(float(format.get("duration", "0"))),
            duration=convert_duration(format.get("duration", "0")),
            size=int(format.get("size", "0")),
            bitrate=convert_bitrate(format.get("bit_rate", "0")),
            streams=[],
            youtube_id=youtube_id,
            title=title,
            youtube_channel=youtube_channel,
            created_at=created_at,
            updated_at=updated_at,
        )
        # Loop through streams and create StreamInfo objects
        for stream in info["streams"]:
            _language = ""
            if "tags" in stream and "language" in stream["tags"]:
                _language = stream["tags"]["language"]
            _duration = "0"
            if "tags" in stream and "DURATION" in stream["tags"]:
                _duration = stream["tags"]["DURATION"]
            if "tags" in stream and "duration" in stream["tags"]:
                _duration = stream["tags"]["duration"]
            stream_info = StreamInfo(
                index=int(stream.get("index", 0)),
                codec_type=str(stream.get("codec_type", "N/A")),
                codec_name=str(stream.get("codec_name", "N/A")),
                coded_height=int(stream.get("coded_height", 0)),
                coded_width=int(stream.get("coded_width", 0)),
                audio_channels=int(stream.get("channels", 0)),
                sample_rate=int(stream.get("sample_rate", 0)),
                language=_language,
                duration=_duration,
            )
            video_info.streams.append(stream_info)
        return video_info
    except quiv.JobCancelledError:
        # The job was cancelled while ffprobe ran. quiv already stopped
        # ffprobe. Let the error reach the scheduler.
        raise
    except subprocess.TimeoutExpired:
        logger.error(
            f"Trailarr stopped ffprobe for '{Path(file_path).name}' after"
            f" {FFPROBE_TIMEOUT} seconds."
        )
    except FileNotFoundError as e:
        # subprocess sets e.filename to the executable when it cannot run
        # ffprobe. Path.stat() sets it to the media file when the file is
        # deleted after the probe. A missing media file at probe time does
        # not raise — ffprobe returns a non-zero exit code instead.
        if e.filename == app_settings.ffprobe_path:
            logger.error(
                "Trailarr cannot find ffprobe at"
                f" '{app_settings.ffprobe_path}'. Set FFPROBE_PATH in the .env"
                " file in APP_DATA_DIR to the full path of the ffprobe"
                " executable."
            )
        else:
            logger.exception(
                f"Trailarr could not read the video information: {str(e)}"
            )
    except Exception as e:
        logger.exception(f"Error extracting video info: {str(e)}")
    return None


def verify_trailer_streams(
    trailer_path: str, min_duration: int = 10, max_duration: int = 1200
) -> bool | None:
    """
    Check if the trailer has audio and video streams. \n
    Args:
        trailer_path (str): Path to the trailer file.
        min_duration (int): Minimum duration of the trailer in seconds. \
            Default is 10 seconds.
        max_duration (int): Maximum duration of the trailer in seconds. \
            Default is 1200 seconds (20 minutes).
    Returns:
        Result (bool | None):
            - True: Trailer has both audio and video streams within duration limits.
            - False: Trailer is missing audio or video streams, or duration is out of bounds.
            - None: File missing, could not be analyzed, duration is zero.
    """
    # Check trailer file exists
    logger.debug(f"Verifying trailer streams for: {trailer_path}")
    if not trailer_path:
        return None
    # Get media analysis for the trailer
    media_info = get_media_info(trailer_path)
    if media_info is None:
        logger.debug(f"No media info found for the trailer: {trailer_path}")
        return None
    # Verify the trailer duration is within the limits
    if not media_info.duration_seconds:
        logger.debug(f"Trailer duration is zero: {trailer_path}")
        return None
    if media_info.duration_seconds < min_duration:
        logger.debug(
            f"Trailer duration less than {min_duration} seconds:"
            f" {media_info.duration_seconds}"
        )
        return False
    if media_info.duration_seconds > max_duration:
        logger.debug(
            f"Trailer duration more than {max_duration} seconds:"
            f" {media_info.duration_seconds}"
        )
        return False
    # Verify the trailer has audio and video streams
    streams = media_info.streams
    if len(streams) == 0:
        logger.debug(f"No streams found in the trailer: {trailer_path}")
        return False
    audio_exists = False
    video_exists = False
    for stream in streams:
        if stream.codec_type == "audio":
            audio_exists = True
        if stream.codec_type == "video":
            video_exists = True
    if not audio_exists:
        logger.debug(f"No audio stream found in the trailer: {trailer_path}")
        return False
    if not video_exists:
        logger.debug(f"No video stream found in the trailer: {trailer_path}")
        return False
    logger.debug(f"Trailer streams verified for: {trailer_path}")
    return True


def verify_and_analyze_trailer(
    trailer_path: str, min_duration: int = 10, max_duration: int = 1200
) -> tuple[bool | None, VideoInfo | None]:
    """
    Verify trailer streams and return the VideoInfo for reuse. \n
    Args:
        trailer_path (str): Path to the trailer file.
        min_duration (int): Minimum duration in seconds. Default is 10.
        max_duration (int): Maximum duration in seconds. Default is 1200. \n
    Returns:
        tuple[bool | None, VideoInfo | None]: Verification result and video info.
            - (True, VideoInfo): Valid trailer with both audio/video streams.
            - (False, None): Missing streams or duration out of bounds.
            - (None, None): File missing, could not be analyzed, or zero duration.
    """
    logger.debug(f"Verifying and analyzing trailer: {trailer_path}")
    if not trailer_path:
        return None, None

    media_info = get_media_info(trailer_path)
    if media_info is None:
        logger.debug(f"No media info found for the trailer: {trailer_path}")
        return None, None

    if not media_info.duration_seconds:
        logger.debug(f"Trailer duration is zero: {trailer_path}")
        return None, None
    if media_info.duration_seconds < min_duration:
        logger.debug(
            f"Trailer duration less than {min_duration} seconds:"
            f" {media_info.duration_seconds}"
        )
        return False, None
    if media_info.duration_seconds > max_duration:
        logger.debug(
            f"Trailer duration more than {max_duration} seconds:"
            f" {media_info.duration_seconds}"
        )
        return False, None

    streams = media_info.streams
    if len(streams) == 0:
        logger.debug(f"No streams found in the trailer: {trailer_path}")
        return False, None

    audio_exists = any(s.codec_type == "audio" for s in streams)
    video_exists = any(s.codec_type == "video" for s in streams)

    if not audio_exists:
        logger.debug(f"No audio stream found in the trailer: {trailer_path}")
        return False, None
    if not video_exists:
        logger.debug(f"No video stream found in the trailer: {trailer_path}")
        return False, None

    logger.debug(f"Trailer verified successfully: {trailer_path}")
    return True, media_info


def get_silence_timestamps(
    file_path: str,
) -> tuple[float | None, float | None]:
    """
    Get silence timestamps using ffmpeg silencedetect filter. \n
    Args:
        file_path (str): Path to the video file. \n
    Returns:
        timestamps (tuple[float|None, float|None]): Silence start and end timestamps \
            if found, None otherwise.
    """
    logger.debug(f"Getting silence timestamps for: {file_path}")
    try:
        # Get silence timestamps using ffmpeg silencedetect filter
        logger.debug(f"Running ffmpeg silencedetect for: {file_path}")
        result = quiv.run_subprocess(
            [
                app_settings.ffmpeg_path,
                "-i",
                file_path,
                # The filter reads only the audio. Without "-vn", ffmpeg
                # also decodes each video frame for the null output.
                "-vn",
                "-af",
                "silencedetect=noise=-30dB:d=3",
                "-f",
                "null",
                "-",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            # ffmpeg cuts long metadata lines, which can split a character
            errors="replace",
            timeout=FFMPEG_TIMEOUT,
        )
        silence_start = None
        silence_end = None
        duration = None
        logger.debug(
            f"Silence detection completed for: {file_path}, parsing results..."
        )
        for line in result.stderr.split("\n"):
            line = line.lower().strip()
            if duration is None and "duration" in line:
                duration_match = re.search(
                    r"duration: (\d+):(\d+):(\d+\.\d+)", line
                )
                if duration_match:
                    hours = int(duration_match.group(1))
                    minutes = int(duration_match.group(2))
                    seconds = float(duration_match.group(3))
                    duration = (hours * 3600) + (minutes * 60) + seconds
            if "silence_start" in line:
                silence_start = float(
                    re.search(r"silence_start: (-?\d+(?:\.\d+)?)", line).group(1)  # type: ignore
                )
            if "silence_end" in line:
                silence_end = float(
                    re.search(r"silence_end: (-?\d+(?:\.\d+)?)", line).group(1)  # type: ignore
                )
        if not silence_start or not silence_end or not duration:
            logger.debug(f"No silence detected in the video: {file_path}")
            return None, None

        # If silence is not found within the last 30 seconds, set silence timestamps to None
        if silence_end < duration - 30.0:
            logger.debug(
                "Silence end timestamp is not within the last 30 seconds of"
                f" the video: {file_path}. Ignoring detected silence."
            )
            return None, None

        # Add 2 seconds to silence start to avoid cutting the audio abruptly
        silence_start = silence_start + 2.0

        # If detected silence is less than 3 seconds from the end, ignore it
        if duration - silence_start < 3.0:
            logger.debug(
                "Silence end timestamp is less than 3 seconds from the"
                f" end of the video: {file_path}. Ignoring detected silence."
            )
            return None, None

        logger.debug(
            f"Silence detected from {silence_start} to {silence_end} "
            f"in video: {file_path} of duration {duration}"
        )
        return silence_start, silence_end
    except quiv.JobCancelledError:
        # The job was cancelled while ffmpeg ran. Let the error propagate.
        raise
    except subprocess.TimeoutExpired:
        logger.error(
            f"Trailarr stopped the silence detection for"
            f" '{Path(file_path).name}' after {FFMPEG_TIMEOUT} seconds."
        )
    except Exception as e:
        logger.exception(
            f"Trailarr could not look for silence in the video: {str(e)}"
        )
    return None, None


def trim_video(
    file_path: str,
    output_file: str,
    start_timestamp: int | float | str,
    end_timestamp: int | float | str,
) -> bool:
    """Trim the video at the end using ffmpeg. \n
    Args:
        file_path (str): Path to the video file.
        output_file (str): Path to save the output file.
        start_timestamp (int | float | str): Start timestamp to trim the video.
        end_timestamp (int | float | str): End timestamp to trim the video. \n
    Returns:
        bool: True if video trimmed successfully, False otherwise.
    Raises:
        Exception: If error occurs while trimming video.
    """
    time = datetime.now()
    logger.debug(
        f"Trimming video from {start_timestamp} to {end_timestamp}:"
        f" {file_path}"
    )
    try:
        # Remove silence part from end of video
        logger.debug(f"Running ffmpeg trim command on video: {file_path}")
        remove_cmd = [
            app_settings.ffmpeg_path,
            "-ss",
            str(start_timestamp),
            "-i",
            file_path,
            "-to",
            str(end_timestamp),
            "-c:v",
            "copy",
            "-c:a",
            "copy",
            "-c:s",
            "copy",
            output_file,
        ]
        remove_result = quiv.run_subprocess(
            remove_cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            # ffmpeg cuts long metadata lines, which can split a character
            errors="replace",
            timeout=FFMPEG_TIMEOUT,
        )
        if remove_result.returncode == 0:
            # print("STDERR:")
            # print(remove_result.stderr)
            timeTook = datetime.now() - time
            logger.debug(
                f"Video trimmed successfully in {timeTook} and saved to:"
                f" {output_file}"
            )
            return True
        else:
            raise Exception(f"FFMPEG Exception: {remove_result.stderr}")
            # print(f"Error: {remove_result.stderr}")
    except quiv.JobCancelledError:
        # The job was cancelled while ffmpeg ran. The output file is
        # incomplete, so remove it and let the error propagate.
        Path(output_file).unlink(missing_ok=True)
        raise
    except subprocess.TimeoutExpired:
        Path(output_file).unlink(missing_ok=True)
        msg = (
            f"Trailarr stopped ffmpeg for '{Path(file_path).name}' after"
            f" {FFMPEG_TIMEOUT} seconds."
        )
        logger.error(msg)
        raise Exception(msg)
    except Exception as e:
        raise Exception(f"Exception while trimming video: {str(e)}")
    # timeTook = datetime.now() - time
    # print(f"Time took: {timeTook}")
    return False


def remove_silence_at_end(file_path: str) -> tuple[str, bool]:
    """
    Remove silence from the end of the video. \n
    Args:
        file_path (str): Path to the video file. \n
    Returns:
        tuple[str, bool]:
            - Path to the trimmed video file
            - flag indicating if trimming was successful.
    """
    logger.info(f"Trailarr looks for silence at the end of '{file_path}'.")
    # Get silence timestamps
    silence_start, silence_end = get_silence_timestamps(file_path)
    if silence_start is None or silence_end is None:
        logger.info("There is no silence at the end of the video.")
        return file_path, False
    # Remove silence from the end of the video
    file_path_obj = Path(file_path)
    tmp_dir = Path(tempfile.gettempdir()) / "trailarr"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    output_file = str(tmp_dir / f"trimmed_{file_path_obj.name}")
    try:
        logger.info(
            "Trailarr found silence at the end of the video. It cuts the"
            f" video at {silence_start}."
        )
        trim_video(file_path, output_file, 0, silence_start)
    except quiv.JobCancelledError:
        # The job was cancelled during the trim. Let the error propagate.
        raise
    except Exception as e:
        # ffmpeg can write the trimmed copy before the error. Remove it:
        # ffmpeg does not overwrite a file, so a copy that stays here
        # stops the next trim of this video.
        Path(output_file).unlink(missing_ok=True)
        # Log error with traceback but return original file to continue processing
        logger.exception(
            f"Trailarr could not remove the silence from the video:"
            f" {str(e)}"
        )
        return file_path, False
    silence_time = silence_end - silence_start
    logger.info(
        f"Trailarr removed {silence_time:.2f} seconds of silence from the"
        f" end of '{file_path}'."
    )
    return output_file, True


# The green band: the "approved for all audiences" card that opens many
# trailers. Trailarr reads the first seconds of the video as small frames,
# 10 a second. A frame is part of the card when most of its middle is
# green, that green is flat (one colour, not grass or a texture), and the
# frame does not move. The card is green behind white text, so the share
# of green pixels is high but not 100%.
GREEN_BAND_LOOK_SECONDS = 20  # the card is always in the first seconds
GREEN_BAND_FPS = 10
GREEN_BAND_WIDTH = 128
GREEN_BAND_HEIGHT = 72
GREEN_BAND_BORDER = 6  # pixels left out at each edge (letterbox bars)
GREEN_BAND_MIN_SECONDS = 1.5  # shorter green is a scene, not the card
GREEN_BAND_MAX_CUT = 15.0  # a longer "card" is a green scene: keep it
GREEN_BAND_MIN_SHARE = 0.35  # share of green pixels in a green frame
GREEN_BAND_MAX_TEXTURE = 1.6  # mean detail in the green of a flat frame
GREEN_BAND_MAX_MOTION = 3.0  # mean change from the frame before or after


class _GreenFrame(BaseModel):
    """What Trailarr measures in one small frame."""

    green: float  # share of green pixels
    black: float  # share of near-black pixels
    brightness: float  # mean of the brightest channel (0 to 255)
    texture: float  # mean detail inside the green: 0 for flat green
    image: Any  # the middle of the frame, to measure motion


def _measure_frame(frame: bytes) -> _GreenFrame:
    """Measure one small RGB24 frame of GREEN_BAND_WIDTH x
    GREEN_BAND_HEIGHT. The border is left out, so a letterbox bar does not
    count."""
    w, h, e = GREEN_BAND_WIDTH, GREEN_BAND_HEIGHT, GREEN_BAND_BORDER
    image = Image.frombytes("RGB", (w, h), frame).crop((e, e, w - e, h - e))
    r, g, b = image.split()
    # Green: g > 50, g > 1.5 r and g > 1.3 b, as masks of 0 or 255.
    bright = g.point(lambda v: 255 if v > 50 else 0)
    over_r = ImageChops.subtract(
        g, r.point(lambda v: min(255, int(v * 1.5)))
    ).point(lambda v: 255 if v > 0 else 0)
    over_b = ImageChops.subtract(
        g, b.point(lambda v: min(255, int(v * 1.3)))
    ).point(lambda v: 255 if v > 0 else 0)
    green = ImageChops.multiply(ImageChops.multiply(bright, over_r), over_b)
    top = ImageChops.lighter(ImageChops.lighter(r, g), b)
    black = top.point(lambda v: 255 if v < 28 else 0)
    green_share = ImageStat.Stat(green).mean[0] / 255
    black_share = ImageStat.Stat(black).mean[0] / 255
    # Detail: how much each pixel differs from its neighbours. Only the
    # inside of the green counts, not the edges of the text.
    inside = green.filter(ImageFilter.MinFilter(5))
    texture = 0.0
    if ImageStat.Stat(inside).sum[0] > 0:
        detail = ImageChops.difference(g, g.filter(ImageFilter.BoxBlur(1)))
        texture = ImageStat.Stat(detail, mask=inside).mean[0]
    return _GreenFrame(
        green=green_share,
        black=black_share,
        brightness=ImageStat.Stat(top).mean[0],
        texture=texture,
        image=image,
    )


def _motion(a: _GreenFrame, b: _GreenFrame) -> float:
    """Mean change of a channel between two frames (0 to 255)."""
    return (
        sum(ImageStat.Stat(ImageChops.difference(a.image, b.image)).mean) / 3
    )


def green_band_end_from_frames(raw: bytes) -> float | None:
    """Find where the green card ends in raw RGB24 frames of
    GREEN_BAND_WIDTH x GREEN_BAND_HEIGHT at GREEN_BAND_FPS. \n
    Args:
        raw (bytes): The frames, one after the other. \n
    Returns:
        float | None: Seconds from the start to the first frame after the
            card and the black frames that follow it. None when the video
            does not open with the card.
    """
    size = GREEN_BAND_WIDTH * GREEN_BAND_HEIGHT * 3
    count = len(raw) // size
    frames = [
        _measure_frame(raw[i * size : (i + 1) * size]) for i in range(count)
    ]
    i = 0
    # Black frames, or the dark frames of a fade-in, can come before the
    # card.
    while i < count and (
        frames[i].black > 0.9
        or (
            frames[i].brightness < 80
            and frames[i].green <= GREEN_BAND_MIN_SHARE
        )
    ):
        i += 1
    start = i
    # The green frames, with the frames where the card fades in or out.
    # The cut is at the first keyframe after these frames, so the last
    # dark frames of a fade-out do not have to be found here.
    while i < count and frames[i].green > GREEN_BAND_MIN_SHARE:
        i += 1
    end_of_green = i
    # The card itself: flat green that does not move, for long enough.
    # Grass, a green wall in a scene, or green that moves is not the card.
    longest = run = 0
    for k in range(start, end_of_green):
        still = (
            k > start
            and _motion(frames[k - 1], frames[k]) <= GREEN_BAND_MAX_MOTION
        ) or (
            k + 1 < end_of_green
            and _motion(frames[k], frames[k + 1]) <= GREEN_BAND_MAX_MOTION
        )
        if frames[k].texture <= GREEN_BAND_MAX_TEXTURE and still:
            run += 1
            longest = max(longest, run)
        else:
            run = 0
    if longest / GREEN_BAND_FPS < GREEN_BAND_MIN_SECONDS:
        return None
    # The black frames between the card and the trailer go too.
    while i < count and frames[i].black > 0.9:
        i += 1
    end = i / GREEN_BAND_FPS
    if end > GREEN_BAND_MAX_CUT:
        return None
    return end


def get_green_band_end(file_path: str) -> float | None:
    """Look for the green card at the start of the video. \n
    Args:
        file_path (str): Path to the video file. \n
    Returns:
        float | None: Seconds to cut from the start, or None when the video
            does not open with the card or ffmpeg could not read it.
    """
    try:
        result = quiv.run_subprocess(
            [
                app_settings.ffmpeg_path,
                "-v",
                "error",
                "-t",
                str(GREEN_BAND_LOOK_SECONDS),
                "-i",
                file_path,
                "-an",
                "-sn",
                "-vf",
                (
                    f"fps={GREEN_BAND_FPS},"
                    f"scale={GREEN_BAND_WIDTH}:{GREEN_BAND_HEIGHT},"
                    "format=rgb24"
                ),
                "-f",
                "rawvideo",
                "-",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=FFMPEG_TIMEOUT,
        )
        if result.returncode != 0:
            logger.debug(
                "Trailarr could not read the start of"
                f" '{Path(file_path).name}' with ffmpeg."
            )
            return None
        return green_band_end_from_frames(result.stdout)
    except quiv.JobCancelledError:
        # The job was cancelled while ffmpeg ran. Let the error propagate.
        raise
    except subprocess.TimeoutExpired:
        logger.error(
            "Trailarr stopped the green band detection for"
            f" '{Path(file_path).name}' after {FFMPEG_TIMEOUT} seconds."
        )
    except Exception as e:
        logger.exception(
            f"Trailarr could not look for the green band in the video: {e}"
        )
    return None


def get_keyframes(
    file_path: str, seconds: float, look: float = 10.0
) -> list[float]:
    """List the keyframes from `seconds` to `seconds + look`. A cut without
    re-encoding must start on a keyframe, and the first keyframe after the
    card is the first frame of the trailer itself in most videos: an
    encoder puts a keyframe at each scene cut. \n
    Args:
        file_path (str): Path to the video file.
        seconds (float): The earliest time for the cut.
        look (float): How many seconds after `seconds` to look. \n
    Returns:
        list[float]: The keyframe times in order. Empty when ffprobe could
            not read them.
    """
    try:
        result = quiv.run_subprocess(
            [
                app_settings.ffprobe_path,
                "-v",
                "error",
                "-select_streams",
                "v:0",
                # The packet flags mark the keyframes without decoding a
                # frame. "-skip_frame nokey" does not work for every codec.
                "-show_entries",
                "packet=pts_time,flags",
                "-read_intervals",
                f"{max(seconds - 1, 0):.3f}%+{look + 1:.3f}",
                "-of",
                "csv=p=0",
                file_path,
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
            timeout=FFPROBE_TIMEOUT,
        )
        times: list[float] = []
        for line in result.stdout.splitlines():
            parts = line.strip().split(",")
            if len(parts) < 2 or "K" not in parts[1]:
                continue
            try:
                times.append(float(parts[0]))
            except ValueError:
                continue
        # A frame time can be a few milliseconds early in the container.
        return sorted(t for t in times if t >= seconds - 0.05)
    except quiv.JobCancelledError:
        raise
    except subprocess.TimeoutExpired:
        logger.error(
            "Trailarr stopped ffprobe for"
            f" '{Path(file_path).name}' after {FFPROBE_TIMEOUT} seconds."
        )
    except Exception as e:
        logger.exception(
            f"Trailarr could not read the keyframes of the video: {e}"
        )
    return []


def get_duration(file_path: str) -> float | None:
    """Get the length of the video in seconds, with the fraction. \n
    Args:
        file_path (str): Path to the video file. \n
    Returns:
        float | None: The length, or None when ffprobe could not read it.
    """
    try:
        result = quiv.run_subprocess(
            [
                app_settings.ffprobe_path,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "csv=p=0",
                file_path,
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
            timeout=FFPROBE_TIMEOUT,
        )
        return float(result.stdout.strip())
    except quiv.JobCancelledError:
        raise
    except Exception:
        return None


def cut_start(file_path: str, output_file: str, seek: float) -> bool:
    """Write a copy of the video that starts at the keyframe at or before
    `seek`. The streams are copied, not encoded again. \n
    Args:
        file_path (str): Path to the video file.
        output_file (str): Path to save the output file.
        seek (float): A time after the keyframe that becomes the first
            frame, and before the next keyframe. \n
    Returns:
        bool: True when the copy was written.
    Raises:
        Exception: If ffmpeg fails.
    """
    cmd = [
        app_settings.ffmpeg_path,
        "-ss",
        f"{seek:.3f}",
        "-i",
        file_path,
        "-map",
        "0",
        "-c",
        "copy",
        "-avoid_negative_ts",
        "make_zero",
        output_file,
    ]
    try:
        result = quiv.run_subprocess(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            # ffmpeg cuts long metadata lines, which can split a character
            errors="replace",
            timeout=FFMPEG_TIMEOUT,
        )
        if result.returncode == 0:
            return True
        raise Exception(f"FFMPEG Exception: {result.stderr}")
    except quiv.JobCancelledError:
        Path(output_file).unlink(missing_ok=True)
        raise
    except subprocess.TimeoutExpired:
        Path(output_file).unlink(missing_ok=True)
        msg = (
            f"Trailarr stopped ffmpeg for '{Path(file_path).name}' after"
            f" {FFMPEG_TIMEOUT} seconds."
        )
        logger.error(msg)
        raise Exception(msg)


def remove_green_band(file_path: str) -> tuple[str, bool]:
    """
    Remove the green "approved for all audiences" card from the start of
    the video. \n
    Args:
        file_path (str): Path to the video file. \n
    Returns:
        tuple[str, bool]:
            - Path to the trimmed video file
            - flag indicating if trimming was successful.
    """
    logger.info(
        f"Trailarr looks for the green band at the start of '{file_path}'."
    )
    band_end = get_green_band_end(file_path)
    if band_end is None:
        logger.info("Trailarr found no green band at the start of the video.")
        return file_path, False
    keyframes = get_keyframes(file_path, band_end)
    if not keyframes or keyframes[0] - band_end > 5.0:
        # Without a keyframe near the end of the card, the cut would also
        # take seconds of the trailer. Keep the video as it is.
        logger.info(
            "Trailarr found the green band but no keyframe right after it,"
            " so it keeps the video as it is."
        )
        return file_path, False
    keyframe = keyframes[0]
    # A seek with stream copy starts at a keyframe before the seek time,
    # and some containers (such as mkv) find it a little before the time.
    # A seek halfway to the next keyframe lands on the right one.
    following = keyframes[1] if len(keyframes) > 1 else keyframe + 1.0
    seek = keyframe + min(0.5, (following - keyframe) / 2)
    file_path_obj = Path(file_path)
    tmp_dir = Path(tempfile.gettempdir()) / "trailarr"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    output_file = str(tmp_dir / f"noband_{file_path_obj.name}")
    Path(output_file).unlink(missing_ok=True)
    try:
        cut_start(file_path, output_file, seek)
    except quiv.JobCancelledError:
        # The job was cancelled. Remove the part of the copy that exists.
        Path(output_file).unlink(missing_ok=True)
        raise
    except Exception as e:
        # ffmpeg can write part of the copy before the error. Remove it.
        Path(output_file).unlink(missing_ok=True)
        logger.exception(
            f"Trailarr could not remove the green band from the video: {e}"
        )
        return file_path, False
    # Check the copy: it must be shorter by the length of the cut, and it
    # must not start with the card. Else keep the video as it is.
    try:
        before = get_duration(file_path)
        after = get_duration(output_file)
        cut_ok = (
            before is not None
            and after is not None
            and abs((before - after) - keyframe) <= 0.3
        )
        clean = cut_ok and get_green_band_end(output_file) is None
    except quiv.JobCancelledError:
        # The job was cancelled during the check. Remove the copy.
        Path(output_file).unlink(missing_ok=True)
        raise
    if not clean:
        Path(output_file).unlink(missing_ok=True)
        logger.info(
            "Trailarr could not cut the green band cleanly, so it keeps the"
            " video as it is."
        )
        return file_path, False
    logger.info(
        f"Trailarr removed the green band ({keyframe:.2f} seconds) from the"
        f" start of '{file_path}'."
    )
    return output_file, True


# folder = "/media/movies/all/Pechi (2024) {imdb-tt33034505}"
# input_file = f"{folder}/Pechi - Trailer-trailer.webm"
# output_file = f"{folder}/Pechi - Trailer 1-trailer.mkv"
# res = get_media_info(input_file)
# print(res)
# if not res:
#     print("No media info")
#     exit(0)
# streams = res.streams
# if not any(stream.codec_type == "audio" for stream in streams):
#     # No audio stream, delete the trailer file
#     print("No audio stream")
# silence_start, silence_end = get_silence_timestamps(input_file)
# We will use the start time of the silence to remove the silent part from the video
# if silence_start is not None and silence_end is not None:
#     detect_silence(
#         input_file,
#         output_file,
#         silence_start,
#     )
# else:
#     print("No silence detected")
