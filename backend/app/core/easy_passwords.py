"""Refuses passwords that attackers try first.

A password can be long and still easy: "Password2026!" has 13 characters, and every list of
stolen passwords contains it. Nobody has to guess it, they only have to read the list.
"""

import re

# The words behind the most common long passwords, compared without numbers and signs.
_COMMON = """
    abc abcd abcdef abcdefgh abcdefghij admin administrator asdf asdfgh asdfghjkl bismillah
    changeme computer cricket default dragon exam examsaathi examsathi football google hello
    helloworld india indian iloveindia iloveyou jaihind jaishreeram krishna letmein login lovely
    master monkey mypassword notes pass passcode password princess qwer qwerty qwertyuiop samsung
    school secret shreeram student study sunshine superman teacher test testing user welcome
    whatever zxcvbnm
"""
COMMON_WORDS = frozenset(_COMMON.split())
LOOKALIKES = str.maketrans("@013457$!", "aoieastsi")


def is_easy(password: str, *, email: str, full_name: str) -> bool:
    lowered = password.lower()
    if lowered.isdigit():  # Often a phone number or a date.
        return True
    if len(set(lowered)) < 5:  # "aaaaaaaaaa" or "abababababab"
        return True
    names = full_name.lower().split()
    own = [email.lower().partition("@")[0], *names, "".join(names), "".join(reversed(names))]
    known = COMMON_WORDS | {_letters(word) for word in own}
    # "P@ssw0rd2026!" is tried as "p@ssw0rd" without its end, and then with normal letters.
    core = re.sub(r"^[\W\d_]+|[\W\d_]+$", "", lowered)
    versions = {_letters(lowered), _letters(core.translate(LOOKALIKES))}
    return any(version == "" or _is_made_of(version, known) for version in versions)


def _letters(text: str) -> str:
    return "".join(character for character in text if character.isalpha())


def _is_made_of(text: str, words: frozenset[str] | set[str]) -> bool:
    """One known word, or the same one repeated: "adminadmin"."""
    return any(word and text == word * (len(text) // len(word)) for word in words)
