from __future__ import annotations

from collections.abc import Callable

from leanc.lang.clang_ast import SYSTEM_ROLES, FileRole
from leanc.rules.preprocessor import linemarker

__all__ = ["system_only_text"]

BLANK_LINE = ""
LINE_SEPARATOR = "\n"


def system_only_text(preprocessed: str, role_of: Callable[[str], FileRole]) -> str:
    kept: list[str] = []
    in_system = False
    for line in preprocessed.split(LINE_SEPARATOR):
        marker = linemarker(line)
        if marker is not None:
            in_system = role_of(marker.file) in SYSTEM_ROLES
            kept.append(line)
        else:
            kept.append(line if in_system else BLANK_LINE)
    return LINE_SEPARATOR.join(kept)
