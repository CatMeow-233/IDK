from __future__ import annotations

import os
import re
from dataclasses import replace
from typing import Any, NamedTuple

from leanc.backends.cbmc.constant_agreement import ran_to_its_end
from leanc.backends.cbmc.execution import ToolProblem, auxiliary_run_problem
from leanc.backends.cbmc.front_end_words import FRONT_END_WORD_RULE_ID, front_end_words
from leanc.backends.cbmc.operand_conversions import CODE_FLAGS, MAX_DUMP_BYTES
from leanc.backends.cbmc.text_agreement import CLANG_TOOL, preprocessed_input_argv, snapshot_file
from leanc.backends.clang import DIAGNOSTIC_FLAGS, preprocess_argv
from leanc.backends.syntax_trees import AST_DUMP_FLAGS
from leanc.backends.wp.entered_files import without_macro_lines
from leanc.backends.wp.gate_state import WpGate
from leanc.foundation.runner import Limits, ProcResult
from leanc.foundation.status import Outcome
from leanc.lang.clang_ast import FUNCTION_DECL, KIND_KEY, NAME_KEY, PLACE_KEY
from leanc.rules.c_text import LITERAL, without_certain_literals
from leanc.rules.clang_tree import IntegerType, RefusedCode, parsed_tree, types_defined_inside
from leanc.rules.enum_operands import (
    FILE_SCOPE, EnumConstants, EnumReading, constant_readings, differing_function, every_constant_is_int, mentions_a_type,
    mentions_an_enum, type_readings, types_by_constants, with_constants_of_the_enum_type,
)
from leanc.rules.gap_kinds import GapKind
from leanc.rules.include_trace import DIRECTIVE_TRACE_SUFFIX
from leanc.rules.preprocessor import origin_lines
from leanc.rules.project_tokens import Token, project_tokens
from leanc.rules.rte_gaps import code_without_a_goal
from leanc.rules.unmodelled_c import unmodelled_code
from leanc.specs.compile_options import is_diagnostic_option

MODEL_GAPS_DETAIL = "model_gaps"
DIAGNOSTIC_PRAGMA_OR_TRACE_RE = re.compile(
    rf"^#(?:pragma (?:GCC|clang) diagnostic .*|.*{re.escape(DIRECTIVE_TRACE_SUFFIX)})$", re.MULTILINE
)
OVERRIDDEN_INITIALIZERS_ONLY = ("-Wno-everything", "-Wsystem-headers", "-Winitializer-overrides")
SYNTAX_OF_PREPROCESSED_INPUT = ("-fsyntax-only", "-x", "cpp-output", "-")
LOST_SIDE_EFFECT_RE = re.compile(r"(?:(.+?):(\d+):)?.*side effects (?:will|may) not occur at run time")
SET_AGAIN_RE = re.compile(r"(.+?):(\d+):(\d+): warning: initializer (?:partially )?overrides prior initialization of this subobject")
VALUE_PART_RE = re.compile(rf"{LITERAL}|<%|[\"(){{}}\[\],;]")
AGGREGATE_STARTS = ("{", "<%", '"')
OPENING, CLOSING = "([", ")]},;"
OVERRIDDEN_INITIALIZER = GapKind(
    "a later initializer sets the same element or member, so the compiled program never evaluates this one, but WP proves "
    "its side effects; delete it",
    rule_id="overridden-initializer",
)
OBJECT_SET_AGAIN = GapKind(
    "an earlier initializer in this list already set a part of this array or structure; Frama-C keeps that part, in the compiled program "
    "this value replaces it as a whole; write one initializer for the whole array or structure",
    rule_id="object-set-again",
)
WORD_OF_CLANG = GapKind(
    "'{}' is code that Frama-C may read differently from clang or drop without a warning; write the code without it",
    rule_id=FRONT_END_WORD_RULE_ID,
)
ENUM_TYPES_DIR = "enum-types"
CODE_ONLY = ("-Wno-everything", "-g0")
ENUM_CONSTANT = GapKind(
    "Frama-C gives a constant of an enum type the type of the enum, most often unsigned int, and C gives it int, so here a comparison "
    "with a negative value, a difference or an overflow check is not the one of the compiled program; write (int)NAME for the constant",
    rule_id="enum-constant",
)
TYPE_INSIDE = GapKind(
    "Frama-C does not keep the scope of a type that is defined inside a function, a parameter list or an expression: it can take another "
    "type of the same name for it or give a constant of the enum another value; define this type on its own outside the functions",
    rule_id="type-inside",
)
ENUMS_READ_AS_ONE = GapKind(
    "an enum of another source has the same constants ({}) and a type of another size or sign, and Frama-C reads the two enums as one; "
    "give the constants of one enum other names",
    rule_id="enums-read-as-one",
)
_COMPILE_ERROR_RE = re.compile(r"^([^:\n]+):(\d+):\d+: (?:fatal )?error: ", re.MULTILINE)


class ModelGap(NamedTuple):
    file: str | None
    line: int | None
    problem: str
    rule_id: str

    def __str__(self) -> str:
        return ":".join([*(str(part) for part in (self.file, self.line) if part), f" {self.problem}"]).lstrip()


class EnumsOfAUnit(NamedTuple):
    as_written: str
    as_frama_c_types_them: str
    are_int_constants: bool
    constant_readings: list[EnumReading]
    type_readings: list[EnumReading]
    types: set[tuple[EnumConstants, IntegerType | None]]


def gaps_in_code(gate: WpGate, declarations: dict[str, list[dict]]) -> list[ModelGap]:
    try:
        found = [*unmodelled_code(declarations), *code_without_a_goal(declarations, gate.spec.effective_cbmc_checks())]
    except RefusedCode as unreadable:
        return [ModelGap(None, None, f"the enum types cannot be read: {unreadable}", rule_id="unread-enum-types")]
    return [ModelGap(os.path.normpath(gap.file), _line(gate, gap.file, gap.offset), gap.problem, gap.rule_id) for gap in found]


def overridden_initializers(gate: WpGate, index: int, clang_text: str) -> list[ModelGap] | None:
    flags = [flag for flag in gate.spec.compile.flags if not is_diagnostic_option(flag)]
    options = [f"-std={gate.spec.language.standard}", *flags, *DIAGNOSTIC_FLAGS, *OVERRIDDEN_INITIALIZERS_ONLY]
    argv = [gate.ctx.tools.clang, *options, *SYNTAX_OF_PREPROCESSED_INPUT]
    code = DIAGNOSTIC_PRAGMA_OR_TRACE_RE.sub("", without_macro_lines(clang_text))
    proc = gate.invoke(f"clang-initializers-{index}", "clang", argv, gate.limits, stdin_data=code.encode())
    if not proc.ok or proc.output_truncated:
        return None
    messages = proc.stderr.splitlines()
    notes = [note for line in messages if (note := LOST_SIDE_EFFECT_RE.match(line))]
    lost = [ModelGap(note[1] and os.path.normpath(note[1]), note[2] and int(note[2]), *OVERRIDDEN_INITIALIZER) for note in notes]
    return [*lost, *_objects_set_again(code, messages)]


def _may_set_a_whole_object(code: str, start: int) -> bool:
    depth = 0
    for part in VALUE_PART_RE.finditer(code, start):
        if part.group().startswith(AGGREGATE_STARTS):
            return True
        if part.group() in CLOSING and depth == 0:
            return False
        depth += (part.group() in OPENING) - (part.group() in ")]")
    return True


def _objects_set_again(code: str, messages: list[str]) -> list[ModelGap]:
    set_again = [message for line in messages if (message := SET_AGAIN_RE.match(line))]
    if not set_again:
        return []
    lines: dict[tuple[str, int], list[tuple[int, str]]] = {}
    start = 0
    for text, origin in zip(code.split("\n"), origin_lines(code), strict=True):
        if origin is not None:
            lines.setdefault((origin.file, origin.line), []).append((start, text))
        start += len(text) + 1
    gaps = []
    for file, line, column in (message.groups() for message in set_again):
        place = (os.path.normpath(file), int(line))
        values = [start + len(text.encode()[: int(column) - 1].decode(errors="ignore")) for start, text in lines.get(place, [])]
        if not values or any(_may_set_a_whole_object(code, value) for value in values):
            gaps.append(ModelGap(*place, *OBJECT_SET_AGAIN))
    return gaps


def words_read_differently(gate: WpGate, codes: list[str]) -> list[ModelGap]:
    sites = front_end_words(gate.ctx, codes).sites
    return [
        ModelGap(site.origin and site.origin.file, site.origin and site.origin.line, *WORD_OF_CLANG.about(site.word)) for site in sites
    ]


def read_types(gate: WpGate, codes: dict[str, str]) -> dict[str, EnumsOfAUnit] | list[ModelGap] | ToolProblem:
    enums: dict[str, EnumsOfAUnit] = {}
    inside: list[ModelGap] = []
    for source, code in codes.items():
        if not mentions_a_type(code):
            continue
        tree = _output(gate, source, _clang_run(gate, source, code, AST_DUMP_FLAGS))
        if isinstance(tree, ToolProblem):
            return tree
        try:
            root = parsed_tree(tree)
            inside += _types_inside(gate, root, code)
            if inside or not mentions_an_enum(code):
                continue
            enums[source] = EnumsOfAUnit(
                as_written=code,
                as_frama_c_types_them=with_constants_of_the_enum_type(root, code),
                are_int_constants=every_constant_is_int(root),
                constant_readings=constant_readings(root),
                type_readings=type_readings(root),
                types=types_by_constants(root),
            )
        except RefusedCode as unreadable:
            return ToolProblem(Outcome.ERROR, f"the types of {source} cannot be read: {unreadable}; no verdict")
    return inside or enums


def _types_inside(gate: WpGate, root: dict, code: str) -> list[ModelGap]:
    origins, project_file = origin_lines(code), snapshot_file(gate.ctx)
    offsets = types_defined_inside(root, without_certain_literals(code.encode("utf-8").decode("latin-1")))
    places = [origins[code.encode("utf-8").count(b"\n", 0, offset)] for offset in offsets]
    named = [(place and project_file(place.file), place) for place in places]
    return [ModelGap(file, place.line, *TYPE_INSIDE) for file, place in dict.fromkeys(named) if file]


def asserted_readings(readings: list[EnumReading], tokens: list[Token]) -> str:
    places = {token.text: token.origin for token in reversed(tokens)}
    named = [(places[reading.word], reading) for reading in readings if reading.word in places]
    return "".join(f'\n# {place.line} "{place.file}"\n{reading.assertion}' for place, reading in named)


def enums_read_as_one(units: dict[str, EnumsOfAUnit]) -> list[ModelGap]:
    gaps: list[ModelGap] = []
    known: dict[EnumConstants, set[IntegerType | None]] = {}
    for source, unit in units.items():
        clashing = {constants for constants, kind in unit.types if known.get(constants, {kind}) != {kind}}
        gaps += [ModelGap(source, None, *ENUMS_READ_AS_ONE.about(", ".join(name for name, _ in constants))) for constants in clashing]
        for constants, kind in unit.types:
            known.setdefault(constants, set()).add(kind)
    return gaps


def misread_enum_constants(
    gate: WpGate, source: str, enums: EnumsOfAUnit, declarations: list[dict]
) -> list[ModelGap] | ToolProblem:
    written = _output(gate, source, _clang_run(gate, source, enums.as_written, CODE_FLAGS))
    if isinstance(written, ToolProblem):
        return written
    tokens = project_tokens(enums.as_written, snapshot_file(gate.ctx), code_only=True)
    readings = asserted_readings([*enums.constant_readings, *enums.type_readings], tokens)
    proc = _clang_run(gate, source, enums.as_frama_c_types_them + readings, CODE_FLAGS)
    refused = _COMPILE_ERROR_RE.findall(proc.stderr) if ran_to_its_end(proc) else []
    if refused:
        return [ModelGap(os.path.normpath(file), int(line), *ENUM_CONSTANT) for file, line in dict.fromkeys(refused)]
    typed = _output(gate, source, proc)
    if isinstance(typed, ToolProblem):
        return typed
    function = differing_function(written, typed)
    return [] if function is None else [_gap_of_function(gate, source, function, declarations)]


def _gap_of_function(gate: WpGate, source: str, function: str, declarations: list[dict]) -> ModelGap:
    defined = (node for node in declarations if node[KIND_KEY] == FUNCTION_DECL and node[NAME_KEY] == function)
    places = [node[PLACE_KEY] for node in defined]
    if function == FILE_SCOPE or not places:
        return ModelGap(source, None, *ENUM_CONSTANT)
    file, offset = places[-1]
    return ModelGap(os.path.normpath(file), _line(gate, file, offset), *ENUM_CONSTANT)


def _clang_run(gate: WpGate, source: str, text: str, flags: tuple[str, ...]) -> ProcResult:
    path = gate.work / ENUM_TYPES_DIR / "unit.i"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    argv = preprocessed_input_argv(preprocess_argv(gate.ctx.tools.clang, gate.ctx, source), (*CODE_ONLY, *flags), str(path))
    proc = gate.ctx.run(argv, limits=_dump_limits(gate), cwd=gate.snapshot)
    gate.invocations.append(proc.to_invocation(CLANG_TOOL))
    return proc


def _output(gate: WpGate, source: str, proc: ProcResult) -> str | ToolProblem:
    return auxiliary_run_problem(f"the clang run that types the enum constants of {source}", proc, _dump_limits(gate)) or proc.stdout


def _dump_limits(gate: WpGate) -> Limits:
    return replace(gate.limits, max_output_bytes=MAX_DUMP_BYTES)


def _line(gate: WpGate, file: str, offset: int) -> int:
    return (gate.snapshot / file).read_bytes().count(b"\n", 0, offset) + 1


def gap_details(gate: WpGate, gaps: list[ModelGap]) -> list[dict[str, Any]]:
    editable = {os.path.normpath(rel) for rel in gate.spec.sources.editable}
    return [{**gap._asdict(), "editable": gap.file in editable} for gap in gaps]


def gaps_outside_editable_code(details: dict) -> list[dict]:
    return [gap for gap in details.get(MODEL_GAPS_DETAIL) or [] if not gap["editable"]]
