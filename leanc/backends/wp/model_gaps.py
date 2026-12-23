from __future__ import annotations

import os
from typing import Any, NamedTuple

from leanc.backends.wp.gate_state import WpGate

MODEL_GAPS_DETAIL = "model_gaps"


class ModelGap(NamedTuple):
    file: str | None
    line: int | None
    problem: str

    def __str__(self) -> str:
        return f"{self.file}:{self.line}: {self.problem}" if self.file else self.problem


def gap_details(gate: WpGate, gaps: list[ModelGap]) -> list[dict[str, Any]]:
    editable = {os.path.normpath(rel) for rel in gate.spec.sources.editable}
    return [{**gap._asdict(), "editable": gap.file in editable} for gap in gaps]


def gaps_outside_editable_code(details: dict) -> list[dict]:
    return [gap for gap in details.get(MODEL_GAPS_DETAIL) or [] if not gap["editable"]]
