from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from leanc.backends.cbmc.execution import ToolProblem, auxiliary_run_problem
from leanc.backends.cbmc.preprocess import REPLACEMENT_CHARACTER
from leanc.backends.cbmc.text_agreement import CLANG_TOOL, PROJECT_TEXT_RULE_ID, TextProblem, snapshot_file
from leanc.backends.clang import preprocess_argv
from leanc.backends.wp.entered_files import kept_machdep_directory
from leanc.backends.wp.failures import TOOL
from leanc.backends.wp.framac_run import FramaCRun
from leanc.backends.wp.gate_state import WpGate
from leanc.backends.wp.installation import framac_libc_dir
from leanc.backends.wp.verdict import Verdict
from leanc.foundation.models import Diagnostic, Location
from leanc.foundation.status import Outcome
from leanc.lang.preprocessed_text import without_comments
from leanc.rules.preprocessor import Origin
from leanc.rules.project_tokens import first_difference, project_tokens

__all__ = ["UnitTexts", "disagreement_with_clang", "frama_c_headers_argv"]

FRAMA_C_HEADERS_FLAGS = ("-nostdinc", "-w", "-D__FILE__=__FC_FILENAME__")
TEXT_CONSEQUENCE = (
    "so WP proved another program text than clang compiles (a branch on a compiler, standard or verifier macro in an "
    "approved header, or a trigraph); no verdict is possible"
)
_DUMPED_MACRO_LINE_RE = re.compile(r"^#(?:define|undef)[ \t].*", re.MULTILINE)


@dataclass(frozen=True)
class UnitTexts:
    source: str
    by_clang: str
    by_frama_c: str


def frama_c_headers_argv(gate: WpGate, source: str, machdep_directory: Path) -> list[str]:
    *options, preprocess_only, rel = preprocess_argv(gate.ctx.tools.clang, gate.ctx, source)
    directories = (machdep_directory, framac_libc_dir(gate.fc))
    return [*options, *FRAMA_C_HEADERS_FLAGS, *(f"-I{directory}" for directory in directories), preprocess_only, rel]


class _Unit:
    def __init__(self, proof: FramaCRun, index: int, texts: UnitTexts):
        self.gate = proof.gate
        self.machdep_directory = kept_machdep_directory(proof.text_dir)
        self.index = index
        self.source = texts.source
        self.proved_code = _DUMPED_MACRO_LINE_RE.sub("", without_comments(texts.by_frama_c))
        self.project_file = snapshot_file(self.gate.ctx)
        self.limits = self.gate.remaining_limits()

    def problem(self) -> ToolProblem | None:
        clang_text = self.clang_text_with_frama_c_headers()
        return clang_text if isinstance(clang_text, ToolProblem) else self.text_difference(clang_text)

    def clang_text_with_frama_c_headers(self) -> str | ToolProblem:
        if self.machdep_directory is None:
            return ToolProblem(Outcome.ERROR, f"Frama-C kept no machine model beside its text of {self.source}; no verdict is possible")
        argv = frama_c_headers_argv(self.gate, self.source, self.machdep_directory)
        proc = self.gate.invoke(f"clang-frama-c-headers-{self.index}", CLANG_TOOL, argv, self.limits)
        return auxiliary_run_problem(f"clang -E of {self.source} with Frama-C's headers", proc, self.limits) or proc.stdout

    def text_difference(self, clang_text: str) -> ToolProblem | None:
        by_clang = project_tokens(clang_text, self.project_file, directive_lines=False)
        by_frama_c = project_tokens(self.proved_code, self.project_file, directive_lines=False)
        undecoded = next((token for token in by_frama_c if REPLACEMENT_CHARACTER in token.text), None)
        if undecoded is not None:
            return self.text_problem(undecoded.origin, "holds bytes that are not valid UTF-8 and cannot be compared")
        difference = first_difference(by_clang, by_frama_c)
        if difference is None:
            return None
        spelled = f"clang: {difference.by_clang!r}; Frama-C: {difference.by_verifier!r}"
        return self.text_problem(difference.origin, f"is not the text Frama-C reads ({spelled})")

    def text_problem(self, origin: Origin, finding: str) -> ToolProblem:
        location = Location(file=origin.file, line=origin.line)
        why = f"the project text clang reads for {self.source} at {location.short()} {finding}, {TEXT_CONSEQUENCE}"
        self.gate.details["project_text"]["problems"].append(TextProblem(self.source, why, location).detail())
        found = Diagnostic(tool=TOOL, rule_id=PROJECT_TEXT_RULE_ID, severity="error", message=why, location=location)
        return ToolProblem(Outcome.ERROR, why, [found])


def disagreement_with_clang(proof: FramaCRun, units: list[UnitTexts]) -> Verdict | None:
    for index, texts in enumerate(units):
        problem = _Unit(proof, index, texts).problem()
        if problem is not None:
            proof.gate.diagnostics += problem.diagnostics
            return Verdict(problem.outcome, problem.summary)
    return None
