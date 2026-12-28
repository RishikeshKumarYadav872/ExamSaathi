"""Cleans names that come from users before we show them anywhere."""

import unicodedata

# Invisible, but needed to write Hindi and other Indian languages correctly.
_ALLOWED_INVISIBLE = {"\u200c", "\u200d"}


def has_hidden_characters(value: str) -> bool:
    return any(is_hidden(character) for character in value)


def reject_hidden_characters(value: str) -> str:
    """For checking names in request bodies."""
    if has_hidden_characters(value):
        raise ValueError("contains hidden characters")
    return value


def file_name_to_title(file_name: str, max_length: int) -> str:
    """Turn an uploaded file name into a safe display name. Never use it as a path."""
    base = file_name.replace("\\", "/").rsplit("/", 1)[-1]
    clean = "".join(character for character in base if not is_hidden(character)).strip()
    return clean[:max_length].strip() or "Untitled"


def is_hidden(character: str) -> bool:
    # Categories starting with C are control and formatting characters. Some of them can
    # reverse text, so that "fdp.exe" is shown as "exe.pdf".
    return unicodedata.category(character)[0] == "C" and character not in _ALLOWED_INVISIBLE
