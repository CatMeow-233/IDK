from __future__ import annotations

import os
import re
from dataclasses import replace
from typing import Any, NamedTuple

from leanc.backends.cbmc.execution import ToolProblem, auxiliary_run_problem
from leanc.backends.cbmc.front_end_words import front_end_words
from leanc.backends.cbmc.operand_conversions import CODE_FLAGS, MAX_DUMP_BYTES
from leanc.backends.cbmc.text_agreement import CLANG_TOOL, preprocessed_input_argv
from leanc.backends.clang import DIAGNOSTIC_FLAGS, preprocess_argv
from leanc.backends.syntax_trees import AST_DUMP_FLAGS
from leanc.backends.wp.entered_files import without_macro_lines
from leanc.backends.wp.gate_state import WpGate
from leanc.foundation.status import Outcome
from leanc.lang.clang_ast import FUNCTION_DECL, KIND_KEY, NAME_KEY, PLACE_KEY
from leanc.rules.clang_tree import RefusedCode, parsed_tree
from leanc.rules.enum_operands import (
    FILE_SCOPE, differing_function, every_constant_is_int, mentions_an_enum, with_constants_of_the_enum_type,
)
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
WORD_OF_CLANG = "'{}' is code that Frama-C may read differently from clang or drop without a warning; write the code without it"
ENUM_TYPES_DIR = "enum-types"
CODE_ONLY = ("-Wno-everything", "-g0")
ENUM_CONSTANT = (
    "Frama-C gives a constant of an enum type the type of the enum, most often unsigned int, and C gives it int, so here a comparison "
    "with a negative value, a difference or an overflow check is not the one of the compiled program; write (int)NAME for the constant"
)


class ModelGap(NamedTuple):
    file: str | None
    line: int | None
    problem: str

    def __str__(self) -> str:
        return ":".join([*(str(part) for part in (self.file, self.line) if part), f" {self.problem}"]).lstrip()


class EnumsOfAUnit(NamedTuple):
    as_written: str
    as_frama_c_types_them: str
    are_int_constants: bool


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


def words_read_differently(gate: WpGate, codes: list[str]) -> list[ModelGap]:
    sites = front_end_words(gate.ctx, codes).sites
    return [
        ModelGap(site.origin and site.origin.file, site.origin and site.origin.line, WORD_OF_CLANG.format(site.word)) for site in sites
    ]


def read_enums(gate: WpGate, codes: dict[str, str]) -> dict[str, EnumsOfAUnit] | ToolProblem:
    read: dict[str, EnumsOfAUnit] = {}
    for source, code in codes.items():
        if not mentions_an_enum(code):
            continue
        tree = _clang_output(gate, source, code, AST_DUMP_FLAGS)
        if isinstance(tree, ToolProblem):
            return tree
        try:
            root = parsed_tree(tree)
            read[source] = EnumsOfAUnit(code, with_constants_of_the_enum_type(root, code), every_constant_is_int(root))
        except RefusedCode as unreadable:
            return ToolProblem(Outcome.ERROR, f"the enum types of {source} cannot be read: {unreadable}; no verdict")
    return read


def misread_enum_constants(
    gate: WpGate, source: str, enums: EnumsOfAUnit, declarations: list[dict]
) -> list[ModelGap] | ToolProblem:
    modules = [_clang_output(gate, source, text, CODE_FLAGS) for text in (enums.as_written, enums.as_frama_c_types_them)]
    failed = next((module for module in modules if isinstance(module, ToolProblem)), None)
    if failed is not None:
        return failed
    function = differing_function(*modules)
    return [] if function is None else [_gap_of_function(gate, source, function, declarations)]


def _gap_of_function(gate: WpGate, source: str, function: str, declarations: list[dict]) -> ModelGap:
    defined = (node for node in declarations if node[KIND_KEY] == FUNCTION_DECL and node[NAME_KEY] == function)
    places = [node[PLACE_KEY] for node in defined]
    if function == FILE_SCOPE or not places:
        return ModelGap(source, None, ENUM_CONSTANT)
    file, offset = places[-1]
    return ModelGap(os.path.normpath(file), _line(gate, file, offset), ENUM_CONSTANT)


def _clang_output(gate: WpGate, source: str, text: str, flags: tuple[str, ...]) -> str | ToolProblem:
    path = gate.work / ENUM_TYPES_DIR / "unit.i"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    argv = preprocessed_input_argv(preprocess_argv(gate.ctx.tools.clang, gate.ctx, source), (*CODE_ONLY, *flags), str(path))
    limits = replace(gate.limits, max_output_bytes=MAX_DUMP_BYTES)
    proc = gate.ctx.run(argv, limits=limits, cwd=gate.snapshot)
    gate.invocations.append(proc.to_invocation(CLANG_TOOL))
    return auxiliary_run_problem(f"the clang run that types the enum constants of {source}", proc, limits) or proc.stdout


def _line(gate: WpGate, file: str, offset: int) -> int:
    return (gate.snapshot / file).read_bytes().count(b"\n", 0, offset) + 1


def gap_details(gate: WpGate, gaps: list[ModelGap]) -> list[dict[str, Any]]:
    editable = {os.path.normpath(rel) for rel in gate.spec.sources.editable}
    return [{**gap._asdict(), "editable": gap.file in editable} for gap in gaps]


def gaps_outside_editable_code(details: dict) -> list[dict]:
    return [gap for gap in details.get(MODEL_GAPS_DETAIL) or [] if not gap["editable"]]
