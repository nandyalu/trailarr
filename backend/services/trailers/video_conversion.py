"""Build the ffmpeg command that converts a download.

The command depends on the codecs the profile asks for and on the hardware
encoder that is available. A codec the encoder does not support falls back
to the CPU rather than failing.
"""

import os
import platform
from app_logger import ModuleLogger

from config.settings import app_settings
from database.models.trailerprofile import TrailerProfileRead
from services.trailers.video_analysis import StreamInfo, get_media_info

logger = ModuleLogger("VideoConversion")

# CPU
# ffmpeg -i input.mkv -c:v libx264 -preset veryfast -crf 22 -c:a aac -b:a 128k -c:s srt -movflags +faststart -tune zerolatency output1-converted3-264-aac-srt-cpu-fast.mkv  # noqa: E501
# ffmpeg -i temp_2206-trailer.mkv -c:v libaom-av1 -preset veryfast -crf 22 -c:a copy output1.mkv  # noqa: E501

# NVIDIA - web optimized options not working
# ffmpeg -hwaccel cuda -hwaccel_output_format cuda -i input.mkv -c:v h264_nvenc -preset fast -cq 22 -c:a aac -b:a 128k -c:s srt output1-converted3-264-aac-srt-nvenc.mkv  # noqa: E501
# ffmpeg -hwaccel cuda -hwaccel_output_format cuda -i test.webm -c:v h264_nvenc -preset fast -cq 22 -af volume=1.5 -c:a aac -b:a 128k -c:s srt -movflags +faststart -tune zerolatency test-264-af-aac-srt-fs-nvenc.mkv  # noqa: E501

# VAAPI (Intel/AMD) - Unified approach using VAAPI for both Intel and AMD GPUs
# Software decode + GPU encode (works for any input codec):
# ffmpeg -init_hw_device vaapi=va:/dev/dri/renderD128 -filter_hw_device va -i output1.mkv -vf format=nv12,hwupload -c:v h264_vaapi -qp 22 -b:v 0 -c:a aac -b:a 128k -c:s srt output1-converted3-264-aac-srt-vaapi.mkv  # noqa: E501


# -movflags +faststart - only applicable to mp4 containers
# -tune zerolatency - applicable to libx264 only, to set different options for different encoders

_AUDIO_CODECS = {
    "aac": "aac",
    "ac3": "ac3",
    "eac3": "eac3",
    "mp3": "libmp3lame",
    "flac": "flac",
    "vorbis": "libvorbis",
    "opus": "libopus",
    "copy": "copy",
}

_SUBTITLES_CODECS = {
    "mov_text": "mov_text",
    "srt": "srt",
    "vtt": "webvtt",
}

_VIDEO_CODECS = {
    "h264": "libx264",
    "h265": "libx265",
    "vp8": "libvpx",
    "vp9": "libvpx-vp9",
    # "av1": "libaom-av1",
    # if av1 is selected and downloaded video is not in av1 codec, then convert to vp9
    "av1": "libvpx-vp9",
}

_VIDEO_CODECS_NVIDIA = {
    "h264": "h264_nvenc",
    "h265": "hevc_nvenc",
    # "vp8": "libvpx",  # hw encoder not available
    # "vp9": "libvpx-vp9",  # hw encoder not available
    "av1": "av1_nvenc",
}

_VIDEO_CODECS_VAAPI = {
    "h264": "h264_vaapi",
    "h265": "hevc_vaapi",
    "vp8": "vp8_vaapi",
    "vp9": "vp9_vaapi",
    "av1": "av1_vaapi",
}

# Windows: Intel QSV (via DirectX / Intel Media SDK)
_VIDEO_CODECS_QSV = {
    "h264": "h264_qsv",
    "h265": "hevc_qsv",
    "vp9": "vp9_qsv",
    "av1": "av1_qsv",
}

# Windows: AMD AMF (Advanced Media Framework)
_VIDEO_CODECS_AMF = {
    "h264": "h264_amf",
    "h265": "hevc_amf",
    "av1": "av1_amf",
}

# macOS: VideoToolbox (Apple's hardware encoder, covers Intel and Apple Silicon)
_VIDEO_CODECS_VIDEOTOOLBOX = {
    "h264": "h264_videotoolbox",
    "h265": "hevc_videotoolbox",
}

_ACODEC_FALLBACK = "opus"
_VCODEC_FALLBACK = "vp9"

# _VIDEO_CODECS_VAAPI = {
#     "h264": "h264_vaapi",
#     "h265": "hevc_vaapi",
#     "vp8": "vp8_vaapi",
#     "vp9": "vp9_vaapi",
#     "av1": "av1_vaapi",
# }

DEFAULT_VOLUME_LEVEL = 100


def _get_video_options_cpu(
    vcodec: str, input_file: str, video_stream: StreamInfo | None = None
) -> list[str]:
    """Generate the ffmpeg video options for CPU. \n
    Args:
        vcodec (str): Video codec to convert to
        input_file (str): Input video file path
        video_stream (StreamInfo, Optional=None): Video stream info
    Returns:
        list[str]: FFMPEG command list."""
    ffmpeg_cmd: list[str] = ["-i", input_file, "-c:v"]
    if vcodec not in _VIDEO_CODECS:
        logger.error(
            f"Trailarr does not support the video codec '{vcodec}'. It uses"
            " the h265 codec."
        )
        vcodec = _VCODEC_FALLBACK
    _vencoder = _VIDEO_CODECS[vcodec]

    # Convert video if current codec is not detected or different
    if video_stream is None or video_stream.codec_name != vcodec:
        if video_stream is None:
            logger.debug(f"Converting video to '{vcodec}' codec")
        else:
            logger.debug(
                f"Converting video from '{video_stream.codec_name}' to"
                f" '{vcodec}' codec"
            )
        ffmpeg_cmd.append(_vencoder)
        ffmpeg_cmd.extend(
            [
                "-preset",
                "veryfast",
                "-crf",
                "22",
                "-vf",
                "format=yuv420p",
                "-pix_fmt",
                "yuv420p",
            ]
        )
    else:
        logger.debug(
            f"Downloaded video is already in required codec: {vcodec}, "
            "copying stream without converting"
        )
        ffmpeg_cmd.append("copy")

    return ffmpeg_cmd


def _get_video_options_nvidia(
    vcodec: str, input_file: str, video_stream: StreamInfo | None = None
) -> list[str]:
    """Generate the ffmpeg video options for NVIDIA.
    Args:
        vcodec (str): Video codec to convert to
        input_file (str): Input video file path
        video_stream (StreamInfo, Optional=None): Video stream info
    Returns:
        list[str]: FFMPEG command list."""
    if vcodec not in _VIDEO_CODECS_NVIDIA:
        logger.warning(
            f"The NVIDIA hardware encoder does not support the video codec"
            f" '{vcodec}'. Trailarr uses the CPU."
        )
        return _get_video_options_cpu(vcodec, input_file, video_stream)

    vencoder = _VIDEO_CODECS_NVIDIA[vcodec]
    video_options: list[str] = [
        "-hwaccel",
        "cuda",
        "-hwaccel_output_format",
        "cuda",
        "-i",
        input_file,
        # "-vf",
        # "scale_cuda=format=nv12",
        "-c:v",
    ]

    if video_stream is None:
        logger.debug(f"Converting video to '{vcodec}' codec")
        video_options.append(vencoder)
        video_options.extend(
            [
                "-preset",
                "fast",
                "-cq",
                "22",
                "-b:v",
                "0",
                # "-pix_fmt",
                # "yuv420p",
            ]
        )
        return video_options

    if video_stream.codec_name == vcodec:
        logger.debug(
            f"Downloaded video is already in required codec: '{vcodec}', "
            "copying stream without converting"
        )
        return ["-i", input_file, "-c:v", "copy"]
    else:
        logger.debug(
            f"Converting video from '{video_stream.codec_name}' to"
            f" '{vcodec}' codec"
        )
        video_options.append(vencoder)
        video_options.extend(
            [
                "-preset",
                "fast",
                "-cq",
                "22",
                "-b:v",
                "0",
                # "-pix_fmt",
                # "yuv420p",
            ]
        )

    return video_options


def _get_video_options_videotoolbox(
    vcodec: str, input_file: str, video_stream: StreamInfo | None = None
) -> list[str]:
    """Generate ffmpeg video options for Apple VideoToolbox (macOS)."""
    if vcodec not in _VIDEO_CODECS_VIDEOTOOLBOX:
        logger.warning(
            f"VideoToolbox does not support the video codec '{vcodec}'."
            " Trailarr uses the CPU."
        )
        return _get_video_options_cpu(vcodec, input_file, video_stream)

    vencoder = _VIDEO_CODECS_VIDEOTOOLBOX[vcodec]

    if video_stream is not None and video_stream.codec_name == vcodec:
        logger.debug(f"Video already in '{vcodec}', copying stream")
        return ["-i", input_file, "-c:v", "copy"]

    logger.debug(f"Converting video to '{vcodec}' using VideoToolbox")
    return [
        "-i",
        input_file,
        "-c:v",
        vencoder,
        "-q:v",
        "65",
        "-b:v",
        "0",
    ]


def _get_video_options_qsv(
    vcodec: str, input_file: str, video_stream: StreamInfo | None = None
) -> list[str]:
    """Generate ffmpeg video options for Intel QSV (Windows)."""
    if vcodec not in _VIDEO_CODECS_QSV:
        logger.warning(
            f"Intel QSV does not support the video codec '{vcodec}'."
            " Trailarr uses the CPU."
        )
        return _get_video_options_cpu(vcodec, input_file, video_stream)

    vencoder = _VIDEO_CODECS_QSV[vcodec]

    if video_stream is not None and video_stream.codec_name == vcodec:
        logger.debug(f"Video already in '{vcodec}', copying stream")
        return ["-i", input_file, "-c:v", "copy"]

    logger.debug(f"Converting video to '{vcodec}' using Intel QSV")
    return [
        "-hwaccel",
        "qsv",
        "-i",
        input_file,
        "-c:v",
        vencoder,
        "-preset",
        "fast",
        "-global_quality",
        "22",
        "-b:v",
        "0",
    ]


def _get_video_options_amf(
    vcodec: str, input_file: str, video_stream: StreamInfo | None = None
) -> list[str]:
    """Generate ffmpeg video options for AMD AMF (Windows)."""
    if vcodec not in _VIDEO_CODECS_AMF:
        logger.warning(
            f"AMD AMF does not support the video codec '{vcodec}'. Trailarr"
            " uses the CPU."
        )
        return _get_video_options_cpu(vcodec, input_file, video_stream)

    vencoder = _VIDEO_CODECS_AMF[vcodec]

    if video_stream is not None and video_stream.codec_name == vcodec:
        logger.debug(f"Video already in '{vcodec}', copying stream")
        return ["-i", input_file, "-c:v", "copy"]

    logger.debug(f"Converting video to '{vcodec}' using AMD AMF")
    return [
        "-i",
        input_file,
        "-c:v",
        vencoder,
        "-quality",
        "balanced",
        "-b:v",
        "0",
    ]


def _get_video_options_vaapi(
    vcodec: str, input_file: str, video_stream: StreamInfo | None = None
) -> list[str]:
    """Generate the ffmpeg video options for Intel/AMD GPU (VAAPI).
    Args:
        vcodec (str): Video codec to convert to
        input_file (str): Input video file path
        video_stream (StreamInfo, Optional=None): Video stream info
    Returns:
        list[str]: FFMPEG command list."""
    if platform.system() == "Darwin":
        # VAAPI doesn't exist on macOS; VideoToolbox covers all GPU vendors
        return _get_video_options_videotoolbox(
            vcodec, input_file, video_stream
        )

    if platform.system() == "Windows":
        # VAAPI is Linux-only; dispatch to the appropriate Windows encoder
        if app_settings.gpu_available_intel and app_settings.gpu_enabled_intel:
            return _get_video_options_qsv(vcodec, input_file, video_stream)
        if app_settings.gpu_available_amd and app_settings.gpu_enabled_amd:
            return _get_video_options_amf(vcodec, input_file, video_stream)
        return _get_video_options_cpu(vcodec, input_file, video_stream)

    if vcodec not in _VIDEO_CODECS_VAAPI:
        logger.warning(
            f"The VAAPI hardware encoder does not support the video codec"
            f" '{vcodec}'. Trailarr uses the CPU."
        )
        return _get_video_options_cpu(vcodec, input_file, video_stream)

    # Use environment variables to get the correct device for Intel or AMD GPU
    device_path = "/dev/dri/renderD128"  # default fallback

    # Check which GPU is enabled and available, prefer Intel over AMD
    if (
        app_settings.gpu_available_intel
        and app_settings.gpu_enabled_intel
        and os.environ.get("GPU_DEVICE_INTEL")
    ):
        device_path = os.environ.get("GPU_DEVICE_INTEL")
        logger.debug(f"Using Intel GPU device: {device_path}")
    elif (
        app_settings.gpu_available_amd
        and app_settings.gpu_enabled_amd
        and os.environ.get("GPU_DEVICE_AMD")
    ):
        device_path = os.environ.get("GPU_DEVICE_AMD")
        logger.debug(f"Using AMD GPU device: {device_path}")
    else:
        logger.debug(f"Using default GPU device: {device_path}")

    # fallback if no env var is set
    if not device_path:
        device_path = "/dev/dri/renderD128"

    vencoder = _VIDEO_CODECS_VAAPI[vcodec]
    # Decode on CPU and only encode on the GPU: a single VAAPI device shared
    # by the filter graph ('hwupload') and the encoder. Forcing HW decode
    # ('-hwaccel vaapi') breaks on GPUs that cannot decode the source codec
    # (e.g. AV1 on pre-Tiger Lake Intel), and a second device created by
    # '-vaapi_device' leaves the encoder without a frames context.
    video_options: list[str] = [
        "-init_hw_device",
        f"vaapi=va:{device_path}",
        "-filter_hw_device",
        "va",
        "-i",
        input_file,
        "-vf",
        "format=nv12,hwupload",
        "-c:v",
    ]

    if video_stream is None:
        logger.debug(f"Converting video to '{vcodec}' codec using VAAPI")
        video_options.append(vencoder)
        video_options.extend(["-qp", "22", "-b:v", "0"])
        return video_options

    if video_stream.codec_name == vcodec:
        logger.debug(
            f"Downloaded video is already in required codec: '{vcodec}', "
            "copying stream without converting"
        )
        return ["-i", input_file, "-c:v", "copy"]
    else:
        logger.debug(
            f"Converting video from '{video_stream.codec_name}' to"
            f" '{vcodec}' codec using VAAPI"
        )
        video_options.append(vencoder)
        video_options.extend(["-qp", "22", "-b:v", "0"])

    return video_options


def _get_video_options(
    vcodec: str,
    input_file: str,
    use_nvidia: bool,
    use_vaapi: bool,
    video_stream: StreamInfo | None = None,
) -> list[str]:
    if vcodec == "copy" or (
        video_stream and video_stream.codec_name == vcodec
    ):
        ffmpeg_cmd: list[str] = ["-i", input_file, "-c:v", "copy"]
        logger.debug("Copying video stream without converting")
        return ffmpeg_cmd
    # First priority: NVIDIA
    if use_nvidia:
        return _get_video_options_nvidia(vcodec, input_file, video_stream)
    # Second priority: Intel/AMD VAAPI
    if use_vaapi:
        return _get_video_options_vaapi(vcodec, input_file, video_stream)
    return _get_video_options_cpu(vcodec, input_file, video_stream)


def _get_audio_options(
    acodec: str, volume_level: int, audio_stream: StreamInfo | None = None
) -> list[str]:
    """Get the audio options for the ffmpeg command.
    Args:
        acodec (str): Audio codec to convert to.
        volume_level (int): Audio volume level.
        audio_stream (StreamInfo, Optional=None): Audio stream info.
    Returns:
        list[str]: FFMPEG command list for audio."""

    # Resolve the audio codec
    if acodec not in _AUDIO_CODECS:
        logger.error(
            f"Trailarr does not support the audio codec '{acodec}'. It uses"
            f" the {_ACODEC_FALLBACK} codec."
        )
        acodec = _ACODEC_FALLBACK
    _aencoder = _AUDIO_CODECS[acodec]

    if volume_level == DEFAULT_VOLUME_LEVEL:
        _COPY_COMMAND = ["-c:a", "copy"]
        # Case 1: Copy audio stream without conversion
        if acodec == "copy":
            logger.debug("Copying audio stream without converting")
            return _COPY_COMMAND
        # Case 2: No volume change, same codec
        if audio_stream and audio_stream.codec_name == acodec:
            logger.debug(
                f"Audio already in '{acodec}', copying stream without"
                " converting"
            )
            return _COPY_COMMAND
        # Case 3: No volume change, convert audio codec
        logger.debug(f"Converting audio to '{acodec}' codec")
        return ["-c:a", _aencoder, "-b:a", "128k"]

    # ===> Apply audio volume level filter if enabled <===
    # Volume level setting is between 1 and 200
    # FFMPEG volume filter expects a value between 0.01 and 10.0
    _volume_level = volume_level * 0.01
    ffmpeg_cmd: list[str] = []
    logger.debug(f"Applying volume level filter: 'volume={_volume_level}'")
    ffmpeg_cmd.extend(["-af", f"volume={_volume_level}"])

    # Case 4: Copy is requested but volume change is needed
    if acodec == "copy":
        if audio_stream:
            _aencoder = _AUDIO_CODECS.get(audio_stream.codec_name, _aencoder)
        logger.debug(
            "Cannot apply volume level filter to 'copy' audio stream, "
            f"converting audio to '{_aencoder}' codec"
        )
    else:
        # Case 5: Convert audio codec with volume change
        logger.debug(f"Converting audio to '{_aencoder}' codec")
    ffmpeg_cmd.extend(["-c:a", _aencoder, "-b:a", "128k"])
    return ffmpeg_cmd


def _get_subtitle_options(
    scodec: str, stream: StreamInfo | None = None
) -> list[str]:
    """Get the subtitle options for the ffmpeg command.
    Args:
        scodec (str): Subtitle codec to convert to.
        stream (StreamInfo, Optional=None): Subtitle stream info.
    Returns:
        list[str]: FFMPEG command list for subtitles."""
    ffmpeg_cmd: list[str] = []
    _scodec = _SUBTITLES_CODECS.get(scodec, "srt")
    if stream is None:
        logger.debug(f"Converting subtitles to {_scodec} format")
    else:
        if stream.codec_name == _scodec:
            logger.debug(
                f"Subtitle already in '{_scodec}' format, copying stream "
                "without converting"
            )
            _scodec = "copy"
        else:
            logger.debug(
                f"Converting subtitles from {stream.codec_name} to"
                f" {_scodec} format"
            )
    ffmpeg_cmd.append("-c:s")
    ffmpeg_cmd.append(_scodec)
    return ffmpeg_cmd


# def _get_web_optimized_options() -> list[str]:
#     """Get the web optimized options for the ffmpeg command."""
#     ffmpeg_cmd: list[str] = []
#     # Add web optimized options if enabled
#     if not app_settings.trailer_web_optimized:
#         return ffmpeg_cmd
#     # Web optimized options are only applicable to mp4 containers
#     if app_settings.trailer_file_format != "mp4":
#         logger.warning(
#             "Web optimized options are only applicable to mp4 containers, "
#             "skipping web optimization"
#         )
#         return ffmpeg_cmd
#     logger.debug("Converting to a web optimized format")
#     ffmpeg_cmd.append("-movflags")
#     ffmpeg_cmd.append("+faststart")
#     return ffmpeg_cmd


def _get_mp4_hevc_tag_options(
    profile: TrailerProfileRead, video_stream: StreamInfo | None
) -> list[str]:
    """Tag H.265 video in an MP4 file as `hvc1`. 

    ffmpeg tags H.265 in MP4 as `hev1` by default. Apple players (QuickTime,
    Apple TV, iPhone, Mac) show no picture for `hev1`, but other players
    play both tags. The tag does not change the video. 

    Args:
        profile (TrailerProfileRead): Trailer profile to use.
        video_stream (StreamInfo | None): Video stream of the download.
    Returns:
        list[str]: The tag options, or an empty list."""
    if profile.file_format != "mp4":
        return []
    # The video is H.265 when the profile converts to it, or when it copies
    # a stream that is H.265 already.
    copies_hevc = (
        profile.video_format == "copy"
        and video_stream is not None
        and video_stream.codec_name == "hevc"
    )
    if profile.video_format == "h265" or copies_hevc:
        return ["-tag:v", "hvc1"]
    return []


def get_ffmpeg_cmd(
    profile: TrailerProfileRead,
    input_file: str,
    output_file: str,
    fallback=False,
) -> list[str]:
    """Generate the ffmpeg command based on the app settings and media streams.
    Args:
        profile (TrailerProfileRead): Trailer profile to use.
        input_file (str): Input video file path.
        output_file (str): Output video file path.
        fallback (bool): If True, hardware acceleration is not used.
    Returns:
        list[str]: FFMPEG command list."""
    # Check if hardware acceleration is enabled
    if fallback:
        logger.debug("Falling back to CPU for conversion")
        use_nvidia = False
        use_vaapi = False
    else:
        # Use individual GPU settings, falling back to global setting if needed
        use_nvidia = (
            app_settings.gpu_available_nvidia
            and app_settings.gpu_enabled_nvidia
        )
        # Use VAAPI for both Intel and AMD GPUs
        use_vaapi = (
            app_settings.gpu_available_intel and app_settings.gpu_enabled_intel
        ) or (app_settings.gpu_available_amd and app_settings.gpu_enabled_amd)
    _video_stream: StreamInfo | None = None
    _audio_stream: StreamInfo | None = None
    _subtitle_stream: StreamInfo | None = None
    # Get the media streams information
    media_info = get_media_info(input_file)
    if media_info is not None:
        for stream in media_info.streams:
            if stream.codec_type == "video":
                _video_stream = stream
            elif stream.codec_type == "audio":
                _audio_stream = stream
            elif stream.codec_type == "subtitle":
                _subtitle_stream = stream
    ffmpeg_cmd: list[str] = [
        app_settings.ffmpeg_path,
        "-hide_banner",
        "-y",
        # "-loglevel",
        # "repeat+level+warning",
    ]
    # Set video specific options
    ffmpeg_cmd.extend(
        _get_video_options(
            profile.video_format,
            input_file,
            use_nvidia,
            use_vaapi,
            _video_stream,
        )
    )
    # Tag H.265 in MP4 so that Apple players show the picture (#760)
    ffmpeg_cmd.extend(_get_mp4_hevc_tag_options(profile, _video_stream))
    # Set audio specific options
    ffmpeg_cmd.extend(
        _get_audio_options(
            profile.audio_format, profile.audio_volume_level, _audio_stream
        )
    )
    # Set subtitle specific options
    if profile.subtitles_enabled:
        # If file format is mp4, replace srt with mov_text
        _profile_subs = profile.subtitles_format
        if profile.file_format == "mp4" and profile.subtitles_format == "srt":
            _profile_subs = "mov_text"
        ffmpeg_cmd.extend(
            _get_subtitle_options(_profile_subs, _subtitle_stream)
        )
    else:
        if _subtitle_stream:
            # Copy subtitles if not enabled, but exist in downloaded video
            logger.debug(
                "Subtitles are not enabled, but subtitles stream exists in "
                "the downloaded video, copying subtitles stream without "
                "converting"
            )
            ffmpeg_cmd.extend(["-c:s", "copy"])
    # # Add web optimized options if enabled
    # ffmpeg_cmd.extend(_get_web_optimized_options())
    # Add output file
    ffmpeg_cmd.append(output_file)

    return ffmpeg_cmd
