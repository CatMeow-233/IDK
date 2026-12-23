from __future__ import annotations

import re
from bisect import bisect_left
from dataclasses import dataclass
from pathlib import Path

from leanc.backends.cbmc.constant_agreement import CLANG_FLAGS, KINDS, NO_VERDICT, ClangConstants
from leanc.backends.cbmc.execution import ToolProblem, auxiliary_run_problem
from leanc.backends.cbmc.preprocess import REPLACEMENT_CHARACTER
from leanc.backends.cbmc.text_agreement import (
    CLANG_TOOL,
    PROJECT_TEXT_RULE_ID,
    PSEUDO_FILE_PREFIX,
    TextProblem,
    file_text,
    macro_read_outside,
    preprocessed_input_argv,
    snapshot_file,
)
from leanc.backends.clang import preprocess_argv
from leanc.backends.wp.argv import build_typing_argv
from leanc.backends.wp.console import parse_console
from leanc.backends.wp.entered_files import MACRO_LINES_FLAG, kept_machdep_directory
from leanc.backends.wp.failures import TOOL, located_error_diagnostics
from leanc.backends.wp.framac_run import FramaCRun
from leanc.backends.wp.gate_state import WpGate
from leanc.backends.wp.installation import framac_libc_dir
from leanc.backends.wp.verdict import Verdict, excerpt
from leanc.foundation.models import Diagnostic, Location
from leanc.foundation.runner import ProcResult
from leanc.foundation.status import Outcome
from leanc.lang.preprocessed_text import without_comments
from leanc.rules.constant_sites import ConstantSite, SiteScanError, array_bound_check, constant_sites, rewritten
from leanc.rules.include_trace import without_directive_trace
from leanc.rules.outside_macros import MacroRead, UnitFiles
from leanc.rules.preprocessor import Origin, identifiers
from leanc.rules.project_tokens import Token, first_difference, project_tokens

__all__ = ["UnitTexts", "disagreement_with_clang"]

ASSERT_FILE = "__FC_FILENAME__"
BEFORE_ASSERT_LINE = ["!=", "0", ",", ASSERT_FILE, ","]
ASSERT_LINE = "<line of the assert>"
FRAMA_C_HEADERS_FLAGS = ("-nostdinc", "-w", MACRO_LINES_FLAG, f"-D__FILE__={ASSERT_FILE}")
LIBRARY_BRANCH = "belongs to a branch on the C library: clang takes it with only one of the system's headers and Frama-C's"
TEXT_CONSEQUENCE = (
    "so WP proved another program text than clang compiles (a branch on a compiler, standard, verifier or C library macro "
    f"in an approved header, or a trigraph); {NO_VERDICT}"
)
MACRO_CONSEQUENCE = f"so a type or a contract of the C library can differ from the build's; {NO_VERDICT}"
OTHER_DECLARATION = "carries an annotation, but the build's text has no code on this line"
CONTRACT_CONSEQUENCE = f"so WP proved another contract than the compiled callers read; {NO_VERDICT}"
CONSTANT_CONSEQUENCE = f"so WP proved the program with other constants than the compiled code has; {NO_VERDICT}"
CONSTANTS_DIR = "constants"
MACRO_LINE_STARTS = (["#", "define"], ["#", "undef"])
_ANNOTATION_START_RE = re.compile(r"/\*@|//@")
_ANNOTATION_RE = re.compile(r"/\*@.*?\*/|//@[^\n]*", re.DOTALL)
_MACRO_LINE_RE = re.compile(r"^#(?:define|undef)[ \t].*", re.MULTILINE)


@dataclass(frozen=True)
class UnitTexts:
    source: str
    by_clang: str
    by_frama_c: str


class _Unit:
    def __init__(self, proof: FramaCRun, index: int, texts: UnitTexts):
        self.gate = proof.gate
        self.machdep_directory = kept_machdep_directory(proof.text_dir)
        self.index = index
        self.source = texts.source
        self.built_text = without_directive_trace(texts.by_clang)
        self.built_code = _without_macro_lines(self.built_text)
        self.annotations = list(_ANNOTATION_RE.finditer(texts.by_frama_c))
        self.proved_text = without_comments(texts.by_frama_c)
        self.proved_code = _without_macro_lines(self.proved_text)
        self.project_file = snapshot_file(self.gate.ctx)
        self.limits = self.gate.limits
        self.constants = ClangConstants(TOOL, self.source, self.limits, layouts_are_compared=False, run=self.run_clang_on)

    def problem(self) -> ToolProblem | None:
        clang_text = self.clang_text_with_frama_c_headers()
        if isinstance(clang_text, ToolProblem):
            return clang_text
        clang_code = _without_macro_lines(clang_text)
        return (
            self.text_difference(clang_code)
            or self.library_branch(clang_text)
            or self.macro_the_library_reads()
            or self.annotated_line_of_frama_c_only()
            or self.macro_an_annotation_reads()
            or self.constant_difference(clang_code)
        )

    def clang_text_with_frama_c_headers(self) -> str | ToolProblem:
        if self.machdep_directory is None:
            return ToolProblem(Outcome.ERROR, f"Frama-C kept no machine model beside its text of {self.source}; {NO_VERDICT}")
        *options, preprocess_only, rel = preprocess_argv(self.gate.ctx.tools.clang, self.gate.ctx, self.source)
        headers = [f"-I{directory}" for directory in (self.machdep_directory, framac_libc_dir(self.gate.fc))]
        argv = [*options, *FRAMA_C_HEADERS_FLAGS, *headers, preprocess_only, rel]
        proc = self.gate.invoke(f"clang-frama-c-headers-{self.index}", CLANG_TOOL, argv, self.limits)
        return auxiliary_run_problem(f"clang -E of {self.source} with Frama-C's headers", proc, self.limits) or proc.stdout

    def text_difference(self, clang_code: str) -> ToolProblem | None:
        by_clang = _without_assert_lines(project_tokens(clang_code, self.project_file, directive_lines=False))
        by_frama_c = _without_assert_lines(project_tokens(self.proved_code, self.project_file, directive_lines=False))
        undecoded = next((token for token in by_frama_c if REPLACEMENT_CHARACTER in token.text), None)
        if undecoded is not None:
            return self.text_problem(undecoded.origin, "holds bytes that are not valid UTF-8 and cannot be compared")
        difference = first_difference(by_clang, by_frama_c)
        if difference is None:
            return None
        spelled = f"clang: {difference.by_clang!r}; Frama-C: {difference.by_verifier!r}"
        return self.text_problem(difference.origin, f"is not the text Frama-C reads ({spelled})")

    def library_branch(self, clang_text: str) -> ToolProblem | None:
        built, shared = self.active_lines(self.built_text), self.active_lines(clang_text)
        differing = next((origin for origin in (*built, *shared) if built.get(origin) != shared.get(origin)), None)
        return None if differing is None else self.text_problem(differing, LIBRARY_BRANCH)

    def active_lines(self, clang_text: str) -> dict[Origin, list[str]]:
        lines: dict[Origin, list[str]] = {}
        for token in project_tokens(clang_text, self.project_file, directive_lines=False):
            if not token.origin.file.startswith(PSEUDO_FILE_PREFIX):
                lines.setdefault(token.origin, []).append(token.text)
        return {origin: words if words[:2] in MACRO_LINE_STARTS else [] for origin, words in lines.items()}

    def macro_the_library_reads(self) -> ToolProblem | None:
        found = self.macro_read_outside(self.built_text) or self.macro_read_outside(self.proved_text)
        if found is None:
            return None
        finding = f"changes the macro {found.macro}, which {found.reader} outside the project reads"
        return self.text_problem(found.changed, finding, MACRO_CONSEQUENCE)

    def macro_read_outside(self, text: str) -> MacroRead | None:
        changes: dict[str, dict[int, str]] = {}
        for origin, words in self.active_lines(text).items():
            changes.setdefault(origin.file, {})[origin.line] = " ".join(words)

        def read(name: str) -> str | None:
            file = self.project_file(name)
            if file is not None:
                changed = changes.get(file, {})
                return "\n".join(changed.get(number, "") for number in range(1, max(changed, default=0) + 1))
            outside = file_text(self.gate.ctx)(name)
            return outside and _ANNOTATION_START_RE.sub("\n", outside)

        return macro_read_outside(self.gate.ctx, UnitFiles(self.project_file, read), text)

    def annotated_line_of_frama_c_only(self) -> ToolProblem | None:
        built_lines = {token.origin for token in project_tokens(self.built_code, self.project_file, directive_lines=False)}
        proved = project_tokens(self.proved_code, self.project_file, directive_lines=False)
        starts = [token.start for token in proved]
        for annotation in self.annotations:
            at = bisect_left(starts, annotation.end())
            if at < len(proved) and proved[at].origin not in built_lines:
                return self.text_problem(proved[at].origin, OTHER_DECLARATION, CONTRACT_CONSEQUENCE)
        return None

    def macro_an_annotation_reads(self) -> ToolProblem | None:
        built, proved = self.macro_changes(self.built_text), self.macro_changes(self.proved_text)
        read, found = set(), identifiers(" ".join(annotation.group() for annotation in self.annotations))
        while found:
            read |= found
            found = {word for name in found for _, words in proved.get(name, ()) for word in words} - read
        for name in sorted(read):
            changed = built.get(name, []), proved.get(name, [])
            if changed[0] != changed[1]:
                finding = f"changes the macro {name}, which an annotation reads, in another way than the text Frama-C reads"
                return self.text_problem((changed[0] or changed[1])[0][0], finding, CONTRACT_CONSEQUENCE)
        return None

    def macro_changes(self, text: str) -> dict[str, list[tuple[Origin, list[str]]]]:
        changes: dict[str, list[tuple[Origin, list[str]]]] = {}
        for origin, words in self.active_lines(text).items():
            if words:
                changes.setdefault(words[2], []).append((origin, words))
        return changes

    def text_problem(self, origin: Origin, finding: str, consequence: str = TEXT_CONSEQUENCE) -> ToolProblem:
        location = Location(file=origin.file, line=origin.line)
        why = f"the project text clang reads for {self.source} at {location.short()} {finding}, {consequence}"
        self.gate.details["project_text"]["problems"].append(TextProblem(self.source, why, location).detail())
        found = Diagnostic(tool=TOOL, rule_id=PROJECT_TEXT_RULE_ID, severity="error", message=why, location=location)
        return ToolProblem(Outcome.ERROR, why, [found])

    def constant_difference(self, clang_code: str) -> ToolProblem | None:
        try:
            proved = constant_sites(self.proved_code, self.project_file)
            if not proved:
                return None
            shared = constant_sites(clang_code, self.project_file)
            built = constant_sites(self.built_code, self.project_file)
        except SiteScanError as unreadable:
            return self.constants.problem(f"the {KINDS} of {self.source} cannot be located: {unreadable}; {NO_VERDICT}")
        if [site.word for site in shared] != [site.word for site in proved] or _places(shared) != _places(built):
            return self.constants.problem(
                f"the {KINDS} of {self.source} cannot be paired: a library macro spells one in only one of the two C libraries "
                f"(build: {len(built)}, Frama-C: {len(proved)}); {NO_VERDICT}"
            )
        values = self.constants.values(self.built_code, dict(enumerate(built)))
        return values if isinstance(values, ToolProblem) else self.refusal_by_frama_c(proved, values)

    def refusal_by_frama_c(self, sites: tuple[ConstantSite, ...], values: dict[int, int]) -> ToolProblem | None:
        path = self.written("frama-c check", rewritten(self.proved_code, dict(enumerate(sites)), array_bound_check(values)))
        argv = build_typing_argv(self.gate.fc, path)
        proc = self.gate.invoke(f"frama-c-check-{self.index}", "frama-c", argv, self.limits, {"TMPDIR": str(path.parent)})
        refused = auxiliary_run_problem(f"the Frama-C run that confirms the constants of {self.source}", proc, self.limits)
        if refused is None or proc.error or proc.timed_out or proc.output_truncated:
            return refused
        console = parse_console(proc.stdout + "\n" + proc.stderr)
        located = next(iter(located_error_diagnostics(console.messages)), None)
        if located is None:
            return self.constants.problem(
                f"Frama-C does not accept the constants clang computes for {self.source} ({excerpt(console.errors)}); {NO_VERDICT}"
            )
        place = Origin(self.project_file(located.location.file), located.location.line)
        by_clang = ", ".join(f"{site.text} = {values[number]}" for number, site in enumerate(sites) if site.origin == place)
        return self.constants.problem(
            f"clang and Frama-C do not agree on a constant of {self.source} at {located.location.short()} (clang: {by_clang}; "
            f"Frama-C on a test of this value: {located.message}), {CONSTANT_CONSEQUENCE}",
            Location(file=place.file, line=place.line),
        )

    def run_clang_on(self, what: str, text: str) -> ProcResult:
        view_argv = preprocess_argv(self.gate.ctx.tools.clang, self.gate.ctx, self.source)
        argv = preprocessed_input_argv(view_argv, CLANG_FLAGS, str(self.written(what, text)))
        return self.gate.invoke(f"{what.replace(' ', '-')}-{self.index}", CLANG_TOOL, argv, self.limits)

    def written(self, what: str, text: str) -> Path:
        path = self.gate.work / CONSTANTS_DIR / str(self.index) / f"{what.replace(' ', '-')}.i"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path


def _without_macro_lines(text: str) -> str:
    return _MACRO_LINE_RE.sub(lambda line: " " * len(line.group()), text)


def _without_assert_lines(tokens: list[Token]) -> list[Token]:
    texts = [token.text for token in tokens]
    lines = {at + len(BEFORE_ASSERT_LINE) for at in range(len(texts)) if texts[at : at + len(BEFORE_ASSERT_LINE)] == BEFORE_ASSERT_LINE}
    return [Token.spelled(ASSERT_LINE, token.origin) if at in lines else token for at, token in enumerate(tokens)]


def _places(sites: tuple[ConstantSite, ...]) -> list[tuple[Origin, str]]:
    return [(site.origin, site.word) for site in sites]


def disagreement_with_clang(proof: FramaCRun, units: list[UnitTexts]) -> Verdict | None:
    for index, texts in enumerate(units):
        problem = _Unit(proof, index, texts).problem()
        if problem is not None:
            proof.gate.diagnostics += problem.diagnostics
            return Verdict(problem.outcome, problem.summary)
    return None
