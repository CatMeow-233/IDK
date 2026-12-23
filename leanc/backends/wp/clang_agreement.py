from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from leanc.backends.cbmc.constant_agreement import CLANG_FLAGS, KINDS, NO_VERDICT, ClangConstants, ran_to_its_end
from leanc.backends.cbmc.execution import ToolProblem, auxiliary_run_problem
from leanc.backends.cbmc.preprocess import REPLACEMENT_CHARACTER
from leanc.backends.cbmc.text_agreement import (
    CLANG_TOOL,
    PROJECT_TEXT_RULE_ID,
    TextProblem,
    preprocessed_input_argv,
    snapshot_file,
)
from leanc.backends.clang import preprocess_argv
from leanc.backends.wp.annotation_agreement import (
    EXPANSION_FLAGS, annotation_tokens, annotations_to_expand, expanded_annotations, parsed_annotations, project_annotations,
)
from leanc.backends.wp.argv import GCC_ENUM_TYPES, build_typing_argv
from leanc.backends.wp.console import ConsoleSummary, parse_console
from leanc.backends.wp.entered_files import MACRO_LINES_FLAG, kept_machdep_directory, without_macro_lines
from leanc.backends.wp.failures import TOOL, located_error_diagnostics
from leanc.backends.wp.framac_run import FramaCRun
from leanc.backends.wp.installation import framac_libc_dir
from leanc.backends.wp.library_reads import LibraryReads, active_lines, reserved_name_argv, reserved_names
from leanc.backends.wp.model_gaps import asserted_readings
from leanc.backends.wp.verdict import Verdict, excerpt
from leanc.foundation.models import Diagnostic, Location
from leanc.foundation.runner import ProcResult
from leanc.foundation.status import Outcome
from leanc.lang.preprocessed_text import without_comments
from leanc.rules.constant_sites import ConstantSite, SiteScanError, array_bound_check, constant_sites, rewritten
from leanc.rules.enum_operands import enum_type_names
from leanc.rules.include_trace import without_directive_trace
from leanc.rules.preprocessor import Origin
from leanc.rules.project_tokens import ATTRIBUTE_WORDS, Token, first_difference, project_tokens, tag_defined_twice

__all__ = ["UnitTexts", "disagreement_with_clang"]

ASSERT_FILE = "__FC_FILENAME__"
BEFORE_ASSERT_LINE = ["!=", "0", ",", ASSERT_FILE, ","]
ASSERT_LINE = "<line of the assert>"
FRAMA_C_HEADERS_FLAGS = ("-nostdinc", "-w", "-C", MACRO_LINES_FLAG, f"-D__FILE__={ASSERT_FILE}")
LIBRARY_BRANCH = "belongs to a branch on the C library: clang takes it with only one of the system's headers and Frama-C's"
ENUM_TYPE_READ_AS_INT = (
    "holds a contract that names an enum type clang's text does not show ({}), and Frama-C read every enum as int; write `enum NAME` in the contract"
)
TEXT_CONSEQUENCE = (
    "so WP proved another program text than clang compiles (a branch on a compiler, standard, verifier or C library macro "
    f"in an approved header, or a trigraph); {NO_VERDICT}"
)
SHARED_TAG = "defines the tag {} of a struct, union or enum a second time, and Frama-C can take the other definition for it"
TAG_CONSEQUENCE = f"so WP can have proved the function with another type; give one of the two another tag; {NO_VERDICT}"
MACRO_CONSEQUENCE = f"so a type, a contract or a macro of the C library can differ from the build's; {NO_VERDICT}"
CONTRACT_CONSEQUENCE = f"so WP proved another contract than the compiled callers read; {NO_VERDICT}"
CONSTANT_CONSEQUENCE = f"so WP proved the program with other constants than the compiled code has; {NO_VERDICT}"
ASSERTION_FAILED = "static assertion failed: "
ENUM_DIFFERENCE = (
    "clang and Frama-C do not agree on an enum of {} at {} (clang: {}), "
    f"{CONSTANT_CONSEQUENCE}; in an enum of the project write (int)NAME for another constant in a definition, and the packed attribute "
    "after the word enum; a constant or an enum type that Frama-C's C library defines otherwise cannot be used"
)
AGREEMENT_DIR = "agreement"


@dataclass(frozen=True)
class UnitTexts:
    source: str
    by_clang: str
    by_frama_c: str
    annotation_pass: str


class _Unit:
    def __init__(self, proof: FramaCRun, index: int, texts: UnitTexts):
        self.gate = proof.gate
        self.machdep_directory = kept_machdep_directory(proof.text_dir)
        self.index = index
        self.texts = texts
        self.source = texts.source
        self.view_argv = preprocess_argv(proof.gate.ctx.tools.clang, proof.gate.ctx, texts.source)
        self.built_text = without_directive_trace(texts.by_clang)
        self.built_code = without_macro_lines(self.built_text)
        self.proved_text = without_comments(texts.by_frama_c)
        self.proved_code = without_macro_lines(self.proved_text)
        self.project_file = snapshot_file(self.gate.ctx)
        self.limits = self.gate.limits
        self.constants = ClangConstants(TOOL, self.source, self.limits, layouts_are_compared=False, run=self.run_clang_on)

    def problem(self) -> ToolProblem | None:
        annotated = self.clang_text_with_frama_c_headers()
        if isinstance(annotated, ToolProblem):
            return annotated
        clang_text = without_comments(annotated)
        clang_code = without_macro_lines(clang_text)
        return (
            self.text_difference(clang_code)
            or self.shared_tag()
            or self.library_branch(clang_text)
            or self.library_read()
            or self.annotation_difference(annotated, clang_code)
            or self.constant_difference(clang_code)
            or self.enum_difference()
        )

    @cached_property
    def proved_contracts(self) -> list[Token]:
        proved = project_annotations(self.texts.by_frama_c, self.project_file)
        parsed = parsed_annotations(self.texts.annotation_pass, proved)
        return annotation_tokens(proved, parsed, self.code_tokens(self.proved_code))

    def clang_text_with_frama_c_headers(self) -> str | ToolProblem:
        if self.machdep_directory is None:
            return ToolProblem(Outcome.ERROR, f"Frama-C kept no machine model beside its text of {self.source}; {NO_VERDICT}")
        *options, preprocess_only, rel = self.view_argv
        headers = [f"-I{directory}" for directory in (self.machdep_directory, framac_libc_dir(self.gate.fc))]
        argv = [*options, *FRAMA_C_HEADERS_FLAGS, *headers, preprocess_only, rel]
        proc = self.clang("clang frama-c headers", argv)
        return auxiliary_run_problem(f"clang -E of {self.source} with Frama-C's headers", proc, self.limits) or proc.stdout

    def text_difference(self, clang_code: str) -> ToolProblem | None:
        by_clang, by_frama_c = (_without_assert_lines(self.code_tokens(code)) for code in (clang_code, self.proved_code))
        undecoded = next((token for token in by_frama_c if REPLACEMENT_CHARACTER in token.text), None)
        if undecoded is not None:
            return self.text_problem(undecoded.origin, "holds bytes that are not valid UTF-8 and cannot be compared")
        difference = first_difference(by_clang, by_frama_c)
        if difference is None:
            return None
        spelled = f"clang: {difference.by_clang!r}; Frama-C: {difference.by_verifier!r}"
        return self.text_problem(difference.origin, f"is not the text Frama-C reads ({spelled})")

    def shared_tag(self) -> ToolProblem | None:
        if ATTRIBUTE_WORDS.isdisjoint(token.text for token in self.code_tokens(self.proved_code)):
            return None
        tag = tag_defined_twice(project_tokens(self.proved_code, self.shown_file, code_only=True))
        return tag and self.text_problem(tag.origin, SHARED_TAG.format(tag.text), TAG_CONSEQUENCE)

    def library_branch(self, clang_text: str) -> ToolProblem | None:
        built, shared = (active_lines(text, self.project_file) for text in (self.built_text, clang_text))
        differing = next((origin for origin in (*built, *shared) if built.get(origin) != shared.get(origin)), None)
        return None if differing is None else self.text_problem(differing, LIBRARY_BRANCH)

    def library_read(self) -> ToolProblem | None:
        library = LibraryReads(self.gate.ctx, self.project_file, self.built_text, self.proved_text)
        found = library.changed_macro()
        if found is None and self.gate.enum_types == GCC_ENUM_TYPES:
            found = library.enum_constant_of_frama_c_only()
        if found is None:
            proc = self.clang("clang reserved names", reserved_name_argv(self.gate.ctx, self.source))
            failed = auxiliary_run_problem(f"the clang run that lists the reserved names of {self.source}", proc, self.limits)
            declared = reserved_names(proc.stderr) if ran_to_its_end(proc) else {}
            if failed is not None and not declared:
                return failed
            found = library.declared_name(declared)
        return None if found is None else self.text_problem(found.origin, found.finding, MACRO_CONSEQUENCE)

    def annotation_difference(self, clang_text: str, clang_code: str) -> ToolProblem | None:
        shared = project_annotations(clang_text, self.project_file)
        path = self.written("annotations", annotations_to_expand(clang_text, shared), suffix=".c")
        *options, preprocess_only, _ = self.view_argv
        proc = self.clang("clang annotations", [*options, *EXPANSION_FLAGS, preprocess_only, str(path)])
        failed = auxiliary_run_problem(f"clang -E of the annotations of {self.source}", proc, self.limits)
        if failed is not None:
            return failed
        by_clang = annotation_tokens(shared, expanded_annotations(proc.stdout), self.code_tokens(clang_code))
        difference = first_difference(by_clang, self.proved_contracts)
        if difference is None:
            return self.enum_type_read_as_int()
        spelled = f"clang: {difference.by_clang!r}; Frama-C: {difference.by_verifier!r}"
        return self.text_problem(difference.origin, f"is not annotated as Frama-C reads it ({spelled})", CONTRACT_CONSEQUENCE)

    def enum_type_read_as_int(self) -> ToolProblem | None:
        if self.gate.enum_types == GCC_ENUM_TYPES:
            return None
        types = enum_type_names(self.proved_code)
        named = next((token for token in self.proved_contracts if token.text in types), None)
        return named and self.text_problem(named.origin, ENUM_TYPE_READ_AS_INT.format(named.text), CONTRACT_CONSEQUENCE)

    def shown_file(self, name: str) -> str:
        return self.project_file(name) or name

    def code_tokens(self, code: str) -> list[Token]:
        return project_tokens(code, self.project_file)

    def text_problem(self, origin: Origin, finding: str, consequence: str = TEXT_CONSEQUENCE) -> ToolProblem:
        location = Location(file=origin.file, line=origin.line or None)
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
        if _places(shared) != _places(built):
            return self.constants.problem(
                f"the {KINDS} of {self.source} cannot be paired: a library macro spells one in only one of the two C libraries "
                f"(build: {len(built)}, Frama-C: {len(proved)}); {NO_VERDICT}"
            )
        values = self.constants.values(self.built_code, dict(enumerate(built)))
        return values if isinstance(values, ToolProblem) else self.refusal_by_frama_c(proved, values)

    def refusal_by_frama_c(self, sites: tuple[ConstantSite, ...], values: dict[int, int]) -> ToolProblem | None:
        console = self.errors_of_frama_c("check", rewritten(self.proved_code, dict(enumerate(sites)), array_bound_check(values)))
        if not isinstance(console, ConsoleSummary):
            return console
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

    def enum_difference(self) -> ToolProblem | None:
        named = [*self.code_tokens(self.proved_code), *self.proved_contracts]
        assertions = asserted_readings(self.gate.enum_readings.get(self.source, []), named)
        console = self.errors_of_frama_c("enum-check", self.proved_code + assertions) if assertions else None
        if not isinstance(console, ConsoleSummary):
            return console
        located = next(iter(located_error_diagnostics(console.messages)), None)
        place = located.location if located else Location(file=self.source)
        reading = located.message.removeprefix(ASSERTION_FAILED) if located else excerpt(console.errors)
        return self.constants.problem(ENUM_DIFFERENCE.format(self.source, place.short(), reading), place)

    def errors_of_frama_c(self, check: str, text: str) -> ConsoleSummary | ToolProblem | None:
        path = self.written(f"frama-c {check}", text)
        argv = build_typing_argv(self.gate.fc, path, self.gate.enum_types)
        proc = self.gate.invoke(f"frama-c-{check}-{self.index}", "frama-c", argv, self.limits, {"TMPDIR": str(path.parent)})
        refused = auxiliary_run_problem(f"the Frama-C run that confirms the constants of {self.source}", proc, self.limits)
        return refused if refused is None or not ran_to_its_end(proc) else parse_console(proc.stdout + "\n" + proc.stderr)

    def run_clang_on(self, what: str, text: str) -> ProcResult:
        return self.clang(what, preprocessed_input_argv(self.view_argv, CLANG_FLAGS, str(self.written(what, text))))

    def clang(self, what: str, argv: list[str]) -> ProcResult:
        return self.gate.invoke(f"{what.replace(' ', '-')}-{self.index}", CLANG_TOOL, argv, self.limits)

    def written(self, what: str, text: str, suffix: str = ".i") -> Path:
        path = self.gate.work / AGREEMENT_DIR / str(self.index) / (what.replace(" ", "-") + suffix)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path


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
