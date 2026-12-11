"""Language names and language codes.

The Arr gives the original language of a media item as a name, such as
'Telugu'. Plex can give a code. TMDB records the language of a video as an
ISO 639-1 code, such as 'te'. A profile with the language `original` must
compare the two, so this module changes a name into a code (Phase 10).
"""

# The value of `TrailerProfile.language` that means "the original language
# of each media item".
ORIGINAL_LANGUAGE = "original"

# The language names of Radarr and Sonarr (`originalLanguage.name`), in
# lower case, with their ISO 639-1 codes. TMDB uses 'no' for Norwegian and
# 'zh' for Chinese.
_NAMES: dict[str, str] = {
    "afrikaans": "af",
    "albanian": "sq",
    "arabic": "ar",
    "azerbaijani": "az",
    "bengali": "bn",
    "bosnian": "bs",
    "bulgarian": "bg",
    "catalan": "ca",
    "chinese": "zh",
    "croatian": "hr",
    "czech": "cs",
    "danish": "da",
    "dutch": "nl",
    "english": "en",
    "estonian": "et",
    "finnish": "fi",
    "flemish": "nl",
    "french": "fr",
    "georgian": "ka",
    "german": "de",
    "greek": "el",
    "hebrew": "he",
    "hindi": "hi",
    "hungarian": "hu",
    "icelandic": "is",
    "indonesian": "id",
    "italian": "it",
    "japanese": "ja",
    "kannada": "kn",
    "korean": "ko",
    "latvian": "lv",
    "lithuanian": "lt",
    "macedonian": "mk",
    "malay": "ms",
    "malayalam": "ml",
    "marathi": "mr",
    "mongolian": "mn",
    "norwegian": "no",
    "persian": "fa",
    "polish": "pl",
    "portuguese": "pt",
    "portuguese (brazil)": "pt",
    "punjabi": "pa",
    "romanian": "ro",
    "romansh": "rm",
    "russian": "ru",
    "serbian": "sr",
    "slovak": "sk",
    "slovenian": "sl",
    "spanish": "es",
    "spanish (latino)": "es",
    "swedish": "sv",
    "tagalog": "tl",
    "tamil": "ta",
    "telugu": "te",
    "thai": "th",
    "turkish": "tr",
    "ukrainian": "uk",
    "urdu": "ur",
    "uzbek": "uz",
    "vietnamese": "vi",
}

# ISO 639-2 codes, which Plex can give, for the same languages.
_ISO_639_2: dict[str, str] = {
    "ara": "ar",
    "ben": "bn",
    "chi": "zh",
    "zho": "zh",
    "cze": "cs",
    "ces": "cs",
    "dan": "da",
    "dut": "nl",
    "nld": "nl",
    "eng": "en",
    "fin": "fi",
    "fre": "fr",
    "fra": "fr",
    "ger": "de",
    "deu": "de",
    "gre": "el",
    "ell": "el",
    "heb": "he",
    "hin": "hi",
    "hun": "hu",
    "ind": "id",
    "ita": "it",
    "jpn": "ja",
    "kan": "kn",
    "kor": "ko",
    "mal": "ml",
    "mar": "mr",
    "nor": "no",
    "per": "fa",
    "fas": "fa",
    "pol": "pl",
    "por": "pt",
    "rum": "ro",
    "ron": "ro",
    "rus": "ru",
    "spa": "es",
    "swe": "sv",
    "tam": "ta",
    "tel": "te",
    "tha": "th",
    "tur": "tr",
    "ukr": "uk",
    "urd": "ur",
    "vie": "vi",
    # #787 review: the languages of `_NAMES` that had no 3-letter code.
    # Where ISO 639-2 has two codes (bibliographic and terminologic),
    # both are here.
    "afr": "af",
    "alb": "sq",
    "sqi": "sq",
    "aze": "az",
    "bos": "bs",
    "bul": "bg",
    "cat": "ca",
    "hrv": "hr",
    "est": "et",
    "geo": "ka",
    "kat": "ka",
    "ice": "is",
    "isl": "is",
    "lav": "lv",
    "lit": "lt",
    "mac": "mk",
    "mkd": "mk",
    "may": "ms",
    "msa": "ms",
    "mon": "mn",
    # TMDB uses 'no' for Norwegian, also for Bokmål and Nynorsk.
    "nob": "no",
    "nno": "no",
    "pan": "pa",
    "roh": "rm",
    "srp": "sr",
    "slo": "sk",
    "slk": "sk",
    "slv": "sl",
    "tgl": "tl",
    "fil": "tl",
    "uzb": "uz",
}


def language_code(value: str | None) -> str:
    """The ISO 639-1 code of a language name or a language code.

    Args:
        value (str | None): A name ('Telugu'), a 2-letter code ('te'), a
            code with a region ('pt-BR'), or a 3-letter code ('tel').

    Returns:
        str: The 2-letter code in lower case. Empty when the language is
            not known.
    """
    text = (value or "").strip().lower()
    if not text:
        return ""
    if text in _NAMES:
        return _NAMES[text]
    primary = text.replace("_", "-").split("-")[0]
    # ASCII only: "中文" is two letters, but not a code.
    if len(primary) == 2 and primary.isascii() and primary.isalpha():
        return primary
    return _ISO_639_2.get(primary, "")


def resolve_language(
    profile_language: str | None, media_language: str | None
) -> str:
    """The language that a profile asks for, for one media item.

    Args:
        profile_language (str | None): The `language` of the profile: a
            code, `original`, or empty for any language.
        media_language (str | None): The original language of the media
            item, as the Arr or Plex gives it.

    Returns:
        str: The code to filter by, or an empty string for any language.
            `original` gives an empty string when the language of the item
            is not known, so the profile then takes any language.
    """
    # TMDB records codes in lower case, and the resolver compares them
    # exactly, so `EN` must ask for `en`.
    wanted = (profile_language or "").strip().lower()
    if wanted == ORIGINAL_LANGUAGE:
        return language_code(media_language)
    return wanted
