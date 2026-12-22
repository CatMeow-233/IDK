from __future__ import annotations

import re
from collections.abc import Sequence

__all__ = ["SHELL_TEXT_CONSEQUENCE", "SHELL_TEXT_RULE_ID", "shell_text_arguments", "shell_text_problem"]

SHELL_TEXT_RULE_ID = "cbmc-shell-text"
FIRST_CHARACTER = r"[\w@%+=:,./-]"
LATER_CHARACTERS = r"[\w@%+=:,./~ -]*"
SHELL_TEXT_CONSEQUENCE = (
    "CBMC hands its preprocessor options to a shell command line, where a character outside letters, digits and "
    "_ @ % + = : , . / - ~ and a blank (~ and the blank not first) can change the command, so CBMC could check other "
    "text than clang compiles; write the value with those characters only, or define the macro in a protected header; "
    "no verdict is possible"
)
MAX_LISTED_ARGUMENTS = 3
_PLAIN_ARGUMENT_RE = re.compile(FIRST_CHARACTER + LATER_CHARACTERS)


def shell_text_arguments(arguments: Sequence[str]) -> list[str]:
    return [argument for argument in arguments if not _PLAIN_ARGUMENT_RE.fullmatch(argument)]


def shell_text_problem(argv: Sequence[str]) -> str | None:
    _tool, *arguments = argv
    found = shell_text_arguments(arguments)
    if not found:
        return None
    shown = ", ".join(repr(argument) for argument in found[:MAX_LISTED_ARGUMENTS])
    more = f" (+{len(found) - MAX_LISTED_ARGUMENTS} more)" if len(found) > MAX_LISTED_ARGUMENTS else ""
    return f"cannot be given {shown}{more}: {SHELL_TEXT_CONSEQUENCE}"
