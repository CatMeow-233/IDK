from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from leanc.rules.preprocessor import flagged_linemarker, identifiers

__all__ = ["PASTE", "LibraryMacros", "library_macros"]

PASTE = "##"
_DEFINITION_RE = re.compile(r"#define (\w+)(?:\(([^)]*)\))? ?(.*)")
_LITERAL_RE = re.compile(r""""(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'""")
_PASTED_RE = re.compile(rf"\w*(?:\s*{PASTE}\s*\w*)+")


@dataclass(frozen=True)
class LibraryMacros:
    named: set[str]
    pasted: dict[str, set[str]]

    def reads(self, macro: str, spelled: set[str], project_pastes: bool) -> bool:
        operands = {operand for pasting in self.pasted.keys() & spelled for operand in self.pasted[pasting]}
        rests = [macro.removeprefix(operand) for operand in operands if macro.startswith(operand)]
        rests += [macro.removesuffix(operand) for operand in operands if macro.endswith(operand)]
        return macro in self.named or any(project_pastes or not rest or rest in spelled for rest in rests)


def library_macros(preprocessed: str, project_file: Callable[[str], str | None]) -> LibraryMacros:
    macros = LibraryMacros(set(), {})
    outside = False
    for line in preprocessed.split("\n"):
        marker = flagged_linemarker(line)
        definition = _DEFINITION_RE.match(line)
        if marker is not None:
            outside = project_file(marker.file) is None
        elif outside and definition is not None:
            name, parameters, body = definition[1], identifiers(definition[2] or ""), _LITERAL_RE.sub(" ", definition[3])
            macros.named.update(identifiers(_PASTED_RE.sub(" ", body)) - parameters)
            macros.pasted.setdefault(name, set()).update(identifiers(" ".join(_PASTED_RE.findall(body))) - parameters)
    return macros
