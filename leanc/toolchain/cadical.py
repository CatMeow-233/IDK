from __future__ import annotations

import os
import re

from leanc.toolchain.lean import find_lean
from leanc.toolchain.tools import find_tool, tool_version

__all__ = [
    "CADICAL",
    "CADICAL_ENV",
    "EACH_SOLUTION_IS_CHECKED",
    "MEASURED_CADICAL",
    "cadical_candidates",
    "cadical_directories",
    "cadical_problem",
    "find_cadical",
]

CADICAL = "cadical"
CADICAL_ENV = "LEANC_CADICAL"
MEASURED_CADICAL = ("2.1.2", "1.7.3")
PATH_THAT_A_SHELL_READS_AS_ONE_WORD_RE = re.compile(r"/[A-Za-z0-9_./+@,-]+")
LIBRARY_DIRECTORY = "lib"
EACH_SOLUTION_IS_CHECKED = {"CADICAL_CHECK": "1", "CADICAL_CHECKPROOF": "0"}


def cadical_candidates() -> list[str]:
    if os.environ.get(CADICAL_ENV):
        found = [find_tool(CADICAL, CADICAL_ENV)]
    else:
        lean = find_lean()
        found = [lean.cadical if lean is not None else None, find_tool(CADICAL)]
    return [os.path.realpath(path) for path in found if path]


def cadical_problem(path: str) -> str | None:
    if not PATH_THAT_A_SHELL_READS_AS_ONE_WORD_RE.fullmatch(path):
        return f"{path!r} holds a character that the shell started by CBMC can read as something else"
    version = tool_version(path)
    if version not in MEASURED_CADICAL:
        return f"{path} reports {version or 'no version'}, not {' or '.join(MEASURED_CADICAL)}"
    return None


def find_cadical() -> str | None:
    return next((path for path in cadical_candidates() if cadical_problem(path) is None), None)


def cadical_directories(path: str) -> tuple[str, ...]:
    programs = os.path.dirname(path)
    libraries = os.path.join(os.path.dirname(programs), LIBRARY_DIRECTORY)
    return (programs, libraries) if os.path.isdir(libraries) else (programs,)
