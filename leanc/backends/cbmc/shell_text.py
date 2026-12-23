from __future__ import annotations

import unicodedata
from collections.abc import Sequence

__all__ = ["SHELL_TEXT_CONSEQUENCE", "SHELL_TEXT_RULE_ID", "shell_text_arguments", "shell_text_problem"]

SHELL_TEXT_RULE_ID = "cbmc-shell-text"
PLAIN_PUNCTUATION = "_@%+=:,./-"
PLAIN_AFTER_THE_FIRST = " ~"
NAME_CATEGORIES = ("L", "M", "N")
SHELL_TEXT_CONSEQUENCE = (
    "CBMC hands its preprocessor options to a shell command line, where a character outside letters, digits and "
    "_ @ % + = : , . / - ~ and the space (~ and the space not first) can change the command, so CBMC could check other "
    "text than clang compiles; write a value with those characters only or define the macro in a protected header, "
    "and rename a file or directory (or move Lean C, when the path is its own); no verdict is possible"
)
MAX_LISTED_ARGUMENTS = 3


def _is_plain(character: str) -> bool:
    return character in PLAIN_PUNCTUATION or unicodedata.category(character).startswith(NAME_CATEGORIES)


def _is_plain_argument(argument: str) -> bool:
    if not argument or not _is_plain(argument[0]):
        return False
    return all(character in PLAIN_AFTER_THE_FIRST or _is_plain(character) for character in argument)


def shell_text_arguments(arguments: Sequence[str]) -> list[str]:
    return [argument for argument in arguments if not _is_plain_argument(argument)]


def shell_text_problem(argv: Sequence[str]) -> str | None:
    _tool, *arguments = argv
    found = shell_text_arguments(arguments)
    if not found:
        return None
    shown = ", ".join(repr(argument) for argument in found[:MAX_LISTED_ARGUMENTS])
    more = f" (+{len(found) - MAX_LISTED_ARGUMENTS} more)" if len(found) > MAX_LISTED_ARGUMENTS else ""
    return f"cannot be given {shown}{more}: {SHELL_TEXT_CONSEQUENCE}"
