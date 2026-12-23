from __future__ import annotations

import os
from typing import Any, NamedTuple

from leanc.backends.wp.gate_state import WpGate
from leanc.rules.acsl import find_annotations
from leanc.rules.unmodelled_c import unmodelled_code

MODEL_GAPS_DETAIL = "model_gaps"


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


def is_annotated(gate: WpGate, file: str, line: int) -> bool:
    path = gate.snapshot / file
    if not path.is_file():
        return False
    text = path.read_text(encoding="utf-8", errors="replace")
    return any(
        text.count("\n", 0, annotation.start) < line <= text.count("\n", 0, annotation.end) + 1
        for annotation in find_annotations(text)
    )


def _line(gate: WpGate, file: str, offset: int) -> int:
    return (gate.snapshot / file).read_bytes().count(b"\n", 0, offset) + 1


def gap_details(gate: WpGate, gaps: list[ModelGap]) -> list[dict[str, Any]]:
    editable = {os.path.normpath(rel) for rel in gate.spec.sources.editable}
    return [{**gap._asdict(), "editable": gap.file in editable} for gap in gaps]


def gaps_outside_editable_code(details: dict) -> list[dict]:
    return [gap for gap in details.get(MODEL_GAPS_DETAIL) or [] if not gap["editable"]]
