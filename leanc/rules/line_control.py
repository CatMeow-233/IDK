from __future__ import annotations

import re
from dataclasses import dataclass

__all__ = ["LineControlNames", "line_control_names"]

_LINE_CONTROL_RE = re.compile(r"^[ \t\f\v]*#[ \t\f\v]*(?:line\b[ \t\f\v]*)?(?P<rest>[0-9].*)$", re.DOTALL)
_PLAIN_LINE_CONTROL_RE = re.compile(
    r'^[0-9]+(?:[ \t]+"(?P<file>(?:[^"\\\x00-\x1f\x7f]|\\[\\"])*)")?(?:[ \t]+[0-9]+)*[ \t]*$', re.DOTALL
)
_ESCAPED_RE = re.compile(r'\\([\\"])')
FIRST_LINE = 1


@dataclass(frozen=True)
class LineControlNames:
    names: frozenset[str]
    unreadable_lines: tuple[int, ...]


def line_control_names(preprocessed: str) -> LineControlNames:
    names: set[str] = set()
    unreadable: list[int] = []
    for number, line in enumerate(preprocessed.split("\n"), FIRST_LINE):
        control = _LINE_CONTROL_RE.match(line)
        if control is None:
            continue
        plain = _PLAIN_LINE_CONTROL_RE.match(control["rest"])
        if plain is None:
            unreadable.append(number)
        elif plain["file"] is not None:
            names.add(_ESCAPED_RE.sub(r"\1", plain["file"]))
    return LineControlNames(frozenset(names), tuple(unreadable))
