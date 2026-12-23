from __future__ import annotations

import os
import re
from typing import Any, NamedTuple

from leanc.backends.wp.gate_state import WpGate
from leanc.rules.unmodelled_c import unmodelled_code

MODEL_GAPS_DETAIL = "model_gaps"
LOST_SIDE_EFFECT_RE = re.compile(r"(?:(.+?):(\d+):)?.*side effects (?:will|may) not occur at run time")
OVERRIDDEN_INITIALIZER = (
    "a later initializer sets the same element or member, so the compiled program never evaluates this one, but WP proves "
    "its side effects; delete it"
)


class ModelGap(NamedTuple):
    file: str | None
    line: int | None
    problem: str

    def __str__(self) -> str:
        return f"{self.file}:{self.line}: {self.problem}" if self.file else self.problem


def gaps_in_code(gate: WpGate, declarations: dict[str, list[dict]]) -> list[ModelGap]:
    return [
        ModelGap(os.path.normpath(found.file), _line(gate, found.file, found.offset), found.problem)
        for found in unmodelled_code(declarations)
    ]


def overridden_initializers(clang_messages: str) -> list[ModelGap]:
    notes = [note for line in clang_messages.splitlines() if (note := LOST_SIDE_EFFECT_RE.match(line))]
    return [ModelGap(note[1] and os.path.normpath(note[1]), note[2] and int(note[2]), OVERRIDDEN_INITIALIZER) for note in notes]


def _line(gate: WpGate, file: str, offset: int) -> int:
    return (gate.snapshot / file).read_bytes().count(b"\n", 0, offset) + 1


def gap_details(gate: WpGate, gaps: list[ModelGap]) -> list[dict[str, Any]]:
    editable = {os.path.normpath(rel) for rel in gate.spec.sources.editable}
    return [{**gap._asdict(), "editable": gap.file in editable} for gap in gaps]


def gaps_outside_editable_code(details: dict) -> list[dict]:
    return [gap for gap in details.get(MODEL_GAPS_DETAIL) or [] if not gap["editable"]]
