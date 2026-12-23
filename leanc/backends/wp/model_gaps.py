from __future__ import annotations

import os
import re
from typing import Any, NamedTuple

from leanc.backends.clang import DIAGNOSTIC_FLAGS
from leanc.backends.wp.entered_files import without_macro_lines
from leanc.backends.wp.gate_state import WpGate
from leanc.rules.include_trace import DIRECTIVE_TRACE_SUFFIX
from leanc.rules.unmodelled_c import unmodelled_code
from leanc.specs.compile_options import is_diagnostic_option

MODEL_GAPS_DETAIL = "model_gaps"
DIAGNOSTIC_PRAGMA_OR_TRACE_RE = re.compile(
    rf"^#(?:pragma (?:GCC|clang) diagnostic .*|.*{re.escape(DIRECTIVE_TRACE_SUFFIX)})$", re.MULTILINE
)
OVERRIDDEN_INITIALIZERS_ONLY = ("-Wno-everything", "-Wsystem-headers", "-Winitializer-overrides")
SYNTAX_OF_PREPROCESSED_INPUT = ("-fsyntax-only", "-x", "cpp-output", "-")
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


def overridden_initializers(gate: WpGate, index: int, clang_text: str) -> list[ModelGap] | None:
    flags = [flag for flag in gate.spec.compile.flags if not is_diagnostic_option(flag)]
    options = [f"-std={gate.spec.language.standard}", *flags, *DIAGNOSTIC_FLAGS, *OVERRIDDEN_INITIALIZERS_ONLY]
    argv = [gate.ctx.tools.clang, *options, *SYNTAX_OF_PREPROCESSED_INPUT]
    code = DIAGNOSTIC_PRAGMA_OR_TRACE_RE.sub("", without_macro_lines(clang_text))
    proc = gate.invoke(f"clang-initializers-{index}", "clang", argv, gate.limits, stdin_data=code.encode())
    if not proc.ok or proc.output_truncated:
        return None
    notes = [note for line in proc.stderr.splitlines() if (note := LOST_SIDE_EFFECT_RE.match(line))]
    return [ModelGap(note[1] and os.path.normpath(note[1]), note[2] and int(note[2]), OVERRIDDEN_INITIALIZER) for note in notes]


def _line(gate: WpGate, file: str, offset: int) -> int:
    return (gate.snapshot / file).read_bytes().count(b"\n", 0, offset) + 1


def gap_details(gate: WpGate, gaps: list[ModelGap]) -> list[dict[str, Any]]:
    editable = {os.path.normpath(rel) for rel in gate.spec.sources.editable}
    return [{**gap._asdict(), "editable": gap.file in editable} for gap in gaps]


def gaps_outside_editable_code(details: dict) -> list[dict]:
    return [gap for gap in details.get(MODEL_GAPS_DETAIL) or [] if not gap["editable"]]
