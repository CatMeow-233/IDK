from __future__ import annotations

import re
from collections.abc import Iterator

from leanc.rules.c_text import WordUse

__all__ = ["escape_uses"]

LONG_OCTAL = (
    "an octal escape followed by a digit, which CBMC reads as a part of the escape and clang as the next character "
    '(end the string after the escape and go on in a new one, "\\101" "1")'
)
NOT_OCTAL = "an escape clang reads as the digit itself and CBMC as an octal number"
ESCAPE_CHARACTER = "the character ESC for clang and the letter for CBMC (write \\033)"
WITH_BRACES = "an escape with braces, which clang decodes and CBMC does not know (write it without braces, such as \\x41 or \\101)"
UNSIGNED_CONSTANT = (
    "a character constant above 127, positive for clang with an unsigned char and negative for CBMC (write the number)"
)
_FIRST_BACKSLASH = r"(?<!\\)(?:\\\\)*+"
_MISREAD_ESCAPE_RE = re.compile(
    rf"{_FIRST_BACKSLASH}\\(?:(?P<octal>[0-7]{{1,3}}+(?=[0-9]))|(?P<digit>[89])|(?P<letter>[eE])|(?P<braces>[xouN]\{{))"
)
_MEANINGS = {"octal": LONG_OCTAL, "digit": NOT_OCTAL, "letter": ESCAPE_CHARACTER, "braces": WITH_BRACES}
_ABOVE_127_RE = re.compile(r"'\\(?:[2-7][0-7]{2}|[xX]0*[89a-fA-F][0-9a-fA-F])'")


def escape_uses(text: str, *, char_is_unsigned: bool = False) -> Iterator[WordUse]:
    for use in _MISREAD_ESCAPE_RE.finditer(text):
        yield WordUse(f"\\{use[use.lastgroup]}", _MEANINGS[use.lastgroup], use.start(use.lastgroup) - 1)
    if char_is_unsigned:
        yield from (WordUse(use.group(), UNSIGNED_CONSTANT, use.start()) for use in _ABOVE_127_RE.finditer(text))
