from __future__ import annotations

from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass, fields, replace
from enum import Enum
from functools import partial
from itertools import chain
from pathlib import Path

from leanc.backends.cbmc.argv import compile_translation
from leanc.backends.cbmc.compile_flags import CBMC_DEFAULT_MODE, CBMC_PREPROCESSOR_STANDARDS, STANDARD_FLAG_PREFIX
from leanc.backends.cbmc.execution import TOOL, ToolProblem, auxiliary_run_problem
from leanc.backends.cbmc.text_agreement import WHOLE_CODE_FLAGS, snapshot_file
from leanc.backends.clang import sandbox_visible_path
from leanc.backends.syntax_trees import AST_DUMP_FLAGS, project_declarations, project_unit
from leanc.foundation.models import Diagnostic, Location
from leanc.foundation.runner import Limits, ProcResult
from leanc.foundation.status import Outcome
from leanc.lang.clang_ast import PLACE_KEY
from leanc.rules.address_values import refuse_address_values
from leanc.rules.array_flows import concerns, copies_a_text_unseen, every_slot, followed_slots
from leanc.rules.array_indexes import array_index_checks, text_checks
from leanc.rules.array_lengths import (
    NO_LENGTH, OUTSIDE_FUNCTIONS, OWN_RECORD, Lengths, length_of, listed_lengths, places_of_two_lengths, refuse_another_program,
    refuse_unwritten_lengths, uses_of_unknown_objects, written_lengths,
)
from leanc.rules.array_sizes import refuse_code_in_array_sizes
from leanc.rules.assembly import assembly_checks
from leanc.rules.bit_field_operands import bit_field_casts
from leanc.rules.byte_flows import byte_flows, bytes_reach_a_truth_value
from leanc.rules.called_pointers import called_pointers
from leanc.rules.clang_nodes import Unit
from leanc.rules.clang_tree import IntegerType, MisreadCode, RefusedCode, Wrap, integer_types, parsed_tree, wrapped
from leanc.rules.constant_objects import ConstantObjects, constant_objects
from leanc.rules.constant_values import EvaluatedCode
from leanc.rules.direct_allocations import refuse_direct_allocations
from leanc.rules.enum_operands import FILE_SCOPE, EnumRewrite, clang_view, differing_function, enum_rewrite, may_read_enums_differently
from leanc.rules.float_conversions import float_to_integer_checks
from leanc.rules.float_quotients import quotient_checks
from leanc.rules.float_updates import float_updates
from leanc.rules.folded_literals import refuse_folded_literals
from leanc.rules.initialisers import refuse_misread_initialisers
from leanc.rules.inserted_checks import COMMENT_START, INSERTED_NAME_RE, INSERTED_PREFIX
from leanc.rules.loop_callees import functions_main_may_run
from leanc.rules.loop_exits import loop_exits
from leanc.rules.loop_headers import refuse_jumps_in_loop_headers
from leanc.rules.member_arrays import ElementKinds, PointerAccess, may_be_one_kind, pointer_accesses
from leanc.rules.missing_checks import (
    dropped_operands, narrowing_checks, product_checks, unsigned_negations, zero_divisor_checks,
)
from leanc.rules.named_arrays import library_access_checks
from leanc.rules.narrow_steps import narrow_steps
from leanc.rules.object_lifetimes import block_ends, refuse_outliving_temporaries
from leanc.rules.overflow_builtins import refuse_inexact_overflow_checks
from leanc.rules.parameter_copies import parameter_copies
from leanc.rules.pointer_checks import arbitrary_start_values, pointer_checks
from leanc.rules.pointer_differences import pointer_differences
from leanc.rules.pointer_stores import LostStore, PointerStore, hidden_places, pointer_stores
from leanc.rules.pointer_uses import compared_pointers, known_object_checks
from leanc.rules.preprocessor import origin_lines
from leanc.rules.recursive_calls import recursive_code
from leanc.rules.skipped_declarations import refuse_skipped_declarations
from leanc.rules.static_values import static_values
from leanc.rules.text_arguments import promoted_arguments
from leanc.rules.truth_values import TruthValueChecks, truth_value_checks, truth_values_behind_pointers
from leanc.rules.typeof_types import names_of_types
from leanc.rules.union_arrays import UnionTexts, union_texts
from leanc.rules.union_owners import UnionOwners
from leanc.rules.unchecked_conversions import CheckedConversions, bit_fields_of_numbers, checked_conversions, checked_enum_reads, refuse_unreported_wraps
from leanc.rules.unprototyped_calls import refuse_function_pointers_of_another_type, refuse_unprototyped_calls
from leanc.rules.unused_functions import without_unused_library_functions
from leanc.rules.variable_arrays import lengths_of_constants, variable_array_checks
from leanc.rules.whole_pointers import whole_pointer_checks
from leanc.rules.writable_literals import (
    LiteralWrite, literal_writes, literals_behind_pointers, refuse_added_names, writers_used_as_values,
)
from leanc.specs.compile_options import CharSignedness, is_char_signedness_option, requested_char_signedness
from leanc.specs.unapplied_flags import without_tool_output
from leanc.toolchain.context import BackendContext

__all__ = [
    "NO_OPERAND_AGREEMENT", "OPERAND_RULE_ID", "ClangRunner", "PointerChecks", "ReadUnit", "WholeProgram", "array_length_problem",
    "operands_converted", "unit_tree", "with_arrays_handed_over",
]

OPERAND_RULE_ID = "operand-types"
MAX_DUMP_BYTES = 512 * 1024 * 1024
TYPE_OPTION_PREFIXES = ("-f", "-m")
SIGNED_OVERFLOW_TRAP = "-ftrapv"
SHORT_ENUM_FLAGS = {"-fshort-enums": True, "-fno-short-enums": False}
GCC_TEXT_FLAGS = (
    "-undef",
    "-D__malloc__(...)=__malloc__",
    "-D_Float32=float",
    "-D_Float64=double",
    "-D_Float32x=double",
    "-D_Float64x=long double",
    "-D_Float128=__float128",
)
QUIET_FLAGS = ("-Wno-everything", "-fno-color-diagnostics", "-fno-caret-diagnostics")
CODE_FLAGS = ("-femit-all-decls", *WHOLE_CODE_FLAGS)
UNSIGNED_OVERFLOW, CONVERSION, NAN = "unsigned-overflow", "conversion", "nan"
FLOAT_OVERFLOW, ENUM_RANGE = "float-overflow", "enum-range"
UNIT_FILE = "unit.c"
AS_WRITTEN = "as written"
CONVERTED = "converted"
WITH_SIGNED_ENUMS = "with signed enums"
NO_OPERAND_AGREEMENT = (
    "CBMC computes some operands, conversions, calls, overflow checks, addresses and initialisers otherwise than clang; Lean C could not show "
    "that it computes this unit as the build does"
)
SHORT_ENUMS_PROBLEM = "-fshort-enums gives enum types the size of char or short, and CBMC does not apply it"
NESTED_TOO_DEEPLY = "an expression is nested too deeply to be read; compute it in several statements"
NAME_IN_USE = f"the text holds the name {{name}}, which starts with {INSERTED_PREFIX} like the names in the code that Lean C inserts"
MEANING_CHANGED = "clang compiles the text with the explicit conversions to other code than the text itself"
SIGN_STILL_READ = (
    "after the explicit conversions clang's code still depends on the sign of an enum type; Lean C does not convert every enum "
    "operand (for example not in a typeof, an array size, a built-in function or inline assembly); cast it to unsigned int there"
)
NOT_CONVERTIBLE_IN_PLACE = (
    "clang does not compile the text with the explicit conversions; an in-place operator on a register object or an enum "
    "bit-field cannot be converted, write `x = x >> 1` instead of `x >>= 1`"
)

ClangRunner = Callable[[str, list[str], Limits], ProcResult]
NO_LENGTHS: Lengths = {}


def _in_parentheses(checks: tuple[Wrap, ...]) -> tuple[Wrap, ...]:
    return tuple(Wrap(check.begin, check.end, "(", ")") for check in checks if check.opening != COMMENT_START)


@dataclass(frozen=True)
class WholeProgram:
    member_arrays: frozenset[str] = frozenset()
    literals: frozenset[str] = frozenset()
    writers_used_as_values: frozenset[str] = frozenset()
    truth_values_behind_pointers: frozenset[str] = frozenset()
    byte_flows: frozenset[str] = frozenset()
    flows_behind_const: frozenset[str] = frozenset()
    lost_const: frozenset[str] = frozenset()
    truth_value_holders: frozenset[str] = frozenset()
    order_checks: frozenset[str] = frozenset()
    array_flows: frozenset[str] = frozenset()
    array_lengths: frozenset[str] = frozenset()
    unions_with_pointers: frozenset[str] = frozenset()
    unions_that_start_open: frozenset[str] = frozenset()
    function_calls: frozenset[str] = frozenset()
    owners_of_unions: frozenset[str] = frozenset()

    def __or__(self, other: WholeProgram) -> WholeProgram:
        return WholeProgram(*(getattr(self, part.name) | getattr(other, part.name) for part in fields(self)))

    @property
    def bytes_in_truth_values(self) -> bool:
        flows = self.byte_flows | self.flows_behind_const if self.lost_const else self.byte_flows
        return bytes_reach_a_truth_value(flows, self.truth_value_holders)

    @property
    def every_text_is_seen(self) -> bool:
        return not copies_a_text_unseen(self.array_flows)

    @property
    def union_owners(self) -> UnionOwners:
        return UnionOwners(self.unions_that_start_open, self.function_calls, self.owners_of_unions)

    @property
    def names_pointers_in_unions(self) -> bool:
        return bool(self.unions_with_pointers) and self.union_owners.leave_the_names


class PointerChecks(Enum):
    NONE = "mandatory_checks"
    EVERY_ACCESS = "mandatory_checks_pointers"
    COPIED_POINTERS = "mandatory_checks_copied_pointers"
    COPIED_BESIDE_AN_OPEN_POINTER = "copied beside an open pointer"
    WITHOUT_OFFSETS = "without offsets"

    @property
    def are_made(self) -> bool:
        return self is not PointerChecks.NONE

    @property
    def in_the_text(self) -> PointerChecks:
        return self if self in (PointerChecks.NONE, PointerChecks.EVERY_ACCESS) else PointerChecks.COPIED_POINTERS

    @property
    def include_comparisons(self) -> bool:
        return self.in_the_text is PointerChecks.COPIED_POINTERS

    @property
    def keep_null(self) -> bool:
        return self in (PointerChecks.COPIED_POINTERS, PointerChecks.WITHOUT_OFFSETS)


@dataclass(frozen=True)
class _PointerChecks:
    pointers: tuple[Wrap, ...]
    mandatory: tuple[Wrap, ...]


@dataclass(frozen=True)
class _Insertions:
    rewrite: EnumRewrite = EnumRewrite((), ())
    held: tuple[Wrap, ...] = ()
    mandatory: tuple[Wrap, ...] = ()
    optional: tuple[Wrap, ...] = ()
    truth_values: TruthValueChecks = TruthValueChecks()
    enum_reads: tuple[Wrap, ...] = ()
    statements: tuple[Wrap, ...] = ()
    accesses: tuple[PointerAccess, ...] = ()
    literal_writes: tuple[LiteralWrite, ...] = ()
    constants: ConstantObjects = ConstantObjects()
    pointers: _PointerChecks | None = None
    copied_pointers: _PointerChecks | None = None
    order: tuple[Wrap, ...] = ()
    stores: tuple[PointerStore, ...] = ()
    hidden_places: tuple[Wrap, ...] = ()
    named_arrays: tuple[Wrap, ...] = ()
    pointed_elements: tuple[Wrap, ...] = ()
    array_flows: frozenset[str] = frozenset()
    unions: UnionTexts = UnionTexts()
    steps: tuple[Wrap, ...] = ()

    def with_pointer_checks(self, asked: PointerChecks) -> _Insertions | None:
        if not asked.are_made:
            return self
        checks = self.copied_pointers if asked.include_comparisons else self.pointers
        return checks and replace(self, mandatory=checks.mandatory, statements=(*self.statements, *checks.pointers))

    @property
    def for_clang(self) -> EnumRewrite:
        around = _in_parentheses((*self.held, *self.optional, *self.mandatory, *self.named_arrays, *self.pointed_elements))
        inside = _in_parentheses((*chain(*self.truth_values), *self.enum_reads))
        return replace(self.rewrite, operands=(*around, *self.rewrite.operands, *inside))

    def every_check(self, text: str, program: WholeProgram) -> str:
        checks = (*self.optional, *self.mandatory, *self.rewrite.operands, *self._truth_values(program), *self.enum_reads)
        return self._beside(text, checks, program)

    def mandatory_checks(self, text: str, program: WholeProgram) -> str:
        return self._beside(text, (*self.mandatory, *self.rewrite.operands, *self._truth_values(program)), program)

    def _truth_values(self, program: WholeProgram) -> tuple[Wrap, ...]:
        checks = self.truth_values
        if program.bytes_in_truth_values:
            return tuple(chain(*checks))
        return checks.in_this_unit + checks.in_shared_functions if program.truth_values_behind_pointers else checks.in_this_unit

    def _beside(self, text: str, checks: tuple[Wrap, ...], program: WholeProgram) -> str:
        addressed = {(element.begin, element.end) for element in self.pointed_elements}
        exact = (
            access.exact
            for access in self.accesses
            if may_be_one_kind(access.kinds, program.member_arrays) and (access.exact.begin, access.exact.end) not in addressed
        )
        written = (
            check
            for write in self.literal_writes
            if program.literals and (write.is_certain or program.writers_used_as_values)
            for check in write.checks
        )
        around = (*self.held, *checks, *self.order, *self.statements, *self.constants.pointers, *written, *self.hidden_places)
        around = (*self.unions.beside(program.union_owners), *around, *self.named_arrays, *self.pointed_elements)
        return wrapped(text, (*around, *exact, *self.steps))


@dataclass(frozen=True)
class ReadUnit:
    checked: str | ToolProblem
    tree: Unit | None = None
    inserted: _Insertions = _Insertions()
    tells: WholeProgram = WholeProgram()
    following: Callable[[Collection[str]], ReadUnit] | None = None

    @property
    def text(self) -> str | ToolProblem:
        return self.text_beside(self.tells)

    def text_beside(self, program: WholeProgram) -> str | ToolProblem:
        return self.checked if isinstance(self.checked, ToolProblem) else self.inserted.every_check(self.checked, program)

    def mandatory_checks_beside(self, program: WholeProgram) -> str:
        return self.inserted.mandatory_checks(self.checked, program)

    def with_order_checks(self, checks: tuple[Wrap, ...]) -> ReadUnit:
        return replace(self, inserted=replace(self.inserted, order=checks))

    def with_exact_stores(self, lost: Collection[LostStore], records: Collection[str] = ()) -> ReadUnit:
        hidden = tuple(hidden_places(self.checked, self.inserted.stores, lost, records))
        return replace(self, inserted=replace(self.inserted, hidden_places=hidden))

    def with_pointer_checks(self, asked: PointerChecks) -> ReadUnit | None:
        inserted = self.inserted.with_pointer_checks(asked)
        return None if inserted is None else replace(self, inserted=inserted)


def with_arrays_handed_over(units: Iterable[ReadUnit], elsewhere: Collection[str] = (), *, by_any_harness: bool = False) -> list[ReadUnit]:
    units = list(units)
    flows = frozenset(elsewhere).union(*(unit.tells.array_flows for unit in units))
    followed = every_slot(flows) if by_any_harness else followed_slots(flows)
    return [unit.following(followed) if unit.following and concerns(unit.tells.array_flows, followed) else unit for unit in units]


def _misread_object(unit: Unit, node: dict, why: str) -> ToolProblem:
    file, line = node[PLACE_KEY]
    place = Location(file=file, line=line)
    summary = f"{place.short()}: {why}"
    found = Diagnostic(tool=TOOL, rule_id=OPERAND_RULE_ID, severity="error", message=summary, location=place)
    return ToolProblem(Outcome.INCONCLUSIVE, summary, [found], unit.name)


def array_length_problem(units: Iterable[Unit], listed: Collection[str]) -> ToolProblem | None:
    units = list(units)
    for unit in units:
        for declaration, why in places_of_two_lengths(unit.declarations, listed):
            return _misread_object(unit, declaration, why)
    uses = [(unit, function, use) for unit in units for function, use in uses_of_unknown_objects(unit.declarations, listed)]
    run = functions_main_may_run(units) | {OUTSIDE_FUNCTIONS} if uses else frozenset()
    for unit, function, use in uses:
        if function in run:
            why = OWN_RECORD if length_of(use) is None else NO_LENGTH
            return _misread_object(unit, use, why.format(name=use["referencedDecl"]["name"]))
    return None


@dataclass(frozen=True)
class _Unit:
    ctx: BackendContext
    limits: Limits
    source: str
    directory: Path
    run: ClangRunner
    checks: Collection[str]

    def refused(self, code: RefusedCode, view: str, text: str) -> ToolProblem:
        outcome = Outcome.INCONCLUSIVE if isinstance(code, MisreadCode) else Outcome.ERROR
        if code.offset is None:
            return self.problem(str(code), outcome)
        origin = origin_lines(text)[view.encode("utf-8").count(b"\n", 0, code.offset)]
        if origin is None:
            return self.problem(str(code), outcome)
        place = Location(file=snapshot_file(self.ctx)(origin.file) or origin.file, line=origin.line)
        return self.problem(f"{place.short()}: {code}", outcome, place=place)

    def problem(
        self, why: str, outcome: Outcome = Outcome.ERROR, function: str = FILE_SCOPE, place: Location | None = None
    ) -> ToolProblem:
        unit = f"{self.source} in {function}()" if function else self.source
        summary = f"{unit}: {NO_OPERAND_AGREEMENT}: {why}"
        location = place or Location(file=self.source, function=function or None)
        found = Diagnostic(tool=TOOL, rule_id=OPERAND_RULE_ID, severity="error", message=summary, location=location)
        return ToolProblem(outcome, summary, [found], self.source)

    def output(self, version: str, text: str, flags: tuple[str, ...]) -> str | ToolProblem:
        path = self.directory / UNIT_FILE
        path.write_text(text, encoding="utf-8")
        mode = compile_translation(self.ctx.spec).standard_mode
        standard = STANDARD_FLAG_PREFIX + CBMC_PREPROCESSOR_STANDARDS[mode.flag if mode else CBMC_DEFAULT_MODE]
        type_options = [
            entry
            for entry in without_tool_output(self.ctx.spec.compile.flags)
            if (entry.startswith(TYPE_OPTION_PREFIXES) or is_char_signedness_option(entry)) and entry != SIGNED_OVERFLOW_TRAP
        ]
        argv = [
            str(self.ctx.tools.clang), standard, *type_options, *GCC_TEXT_FLAGS, *QUIET_FLAGS, *flags, sandbox_visible_path(path),
        ]
        limits = replace(self.limits, max_output_bytes=MAX_DUMP_BYTES)
        what = f"clang {'tree' if flags is AST_DUMP_FLAGS else 'code'} of {self.source} ({version})"
        proc = self.run(what, argv, limits)
        failed = auxiliary_run_problem(what, proc, limits)
        if failed is None:
            return proc.stdout
        refused_conversion = version == CONVERTED and failed.outcome is Outcome.ERROR
        return self.problem(f"{NOT_CONVERTIBLE_IN_PLACE}: {failed.summary}" if refused_conversion else failed.summary, failed.outcome)

    def syntax(self, text: str) -> tuple[dict, Unit] | ToolProblem:
        dump = self.output(AS_WRITTEN, clang_view(text), AST_DUMP_FLAGS)
        if isinstance(dump, ToolProblem):
            return dump
        try:
            root = parsed_tree(dump)
            return root, project_unit(self.source, root, text, self.ctx.snapshot_dir)
        except RefusedCode as unreadable:
            return self.problem(str(unreadable))

    def is_editable(self, file: str) -> bool:
        return (snapshot_file(self.ctx)(file) or file) in self.ctx.spec.sources.editable

    def with_array_lengths(self, text: str, known: Lengths) -> tuple[str, dict, Unit, frozenset[str]] | ToolProblem:
        syntax = self.syntax(text)
        if isinstance(syntax, ToolProblem):
            return syntax
        [root, tree], view = syntax, clang_view(text)
        try:
            listed, written = listed_lengths(root, self.is_editable), written_lengths(root, view, known)
            if written:
                text = wrapped(text, written)
                completed = self.syntax(text)
                if isinstance(completed, ToolProblem):
                    return completed
                refuse_another_program(root, completed[0])
                [root, tree], view = completed, clang_view(text)
            refuse_unwritten_lengths(root, known)
        except RefusedCode as refused:
            return self.refused(refused, view, text)
        return text, root, tree, listed

    @property
    def integers(self) -> dict[str, IntegerType]:
        return integer_types(char_is_unsigned=requested_char_signedness(self.ctx.spec.compile.flags) is CharSignedness.UNSIGNED)

    def insertions(self, root: dict, view: str, elements: ElementKinds, followed: Collection[str]) -> _Insertions:
        refuse_added_names(view)
        refuse_code_in_array_sizes(root)
        refuse_skipped_declarations(root)
        refuse_jumps_in_loop_headers(root)
        refuse_misread_initialisers(root, view)
        refuse_inexact_overflow_checks(root, view, elements.integers)
        refuse_address_values(root, view)
        refuse_direct_allocations(root)
        refuse_unprototyped_calls(root, view)
        refuse_function_pointers_of_another_type(root, view)
        refuse_outliving_temporaries(root, view)
        refuse_folded_literals(root, view)
        code = EvaluatedCode.of(root, view, elements.integers)
        written = (*static_values(code), *lengths_of_constants(root, view))
        rewrite = enum_rewrite(root, view).with_casts((*bit_field_casts(root, view), *promoted_arguments(root), *written))
        wraps_are_reported = UNSIGNED_OVERFLOW in self.checks
        conversions, negations = CheckedConversions(), ()
        if wraps_are_reported:
            refuse_unreported_wraps(code)
            negations = unsigned_negations(code)
        if CONVERSION in self.checks:
            conversions = checked_conversions(code, wraps_are_reported=wraps_are_reported)
        products = product_checks(code) if NAN in self.checks else ()
        narrowings = narrowing_checks(code) if FLOAT_OVERFLOW in self.checks else ()
        enum_reads = checked_enum_reads(code) if ENUM_RANGE in self.checks else ()
        casts = (*conversions.into_enums, *rewrite.operands, *conversions.of_bit_fields, *negations)
        accesses, pointers = pointer_accesses(code, elements), known_object_checks(root, view)
        copied_pointers = None if pointers is None else (*pointers, *compared_pointers(root))
        differences = pointer_differences(root, view)
        read_again = (*differences, *casts, *(access.exact for access in accesses))
        bit_fields = bit_fields_of_numbers(code)
        texts, accesses_by_the_library = text_checks(code, elements), library_access_checks(code, elements, followed)
        other_checks = (
            *array_index_checks(code, {*texts.rows_in_use, *accesses_by_the_library.rows_in_use}, self.ctx.spec.verification.object_bits),
            *texts.checks,
            *accesses_by_the_library.calls,
            *zero_divisor_checks(code),
            *float_to_integer_checks(code, bit_fields),
            *dropped_operands(code),
            *pointer_checks(root),
            *whole_pointer_checks(code, elements),
            *variable_array_checks(root, view),
        )

        def beside_the_quotients(inserted: tuple[Wrap, ...]) -> tuple[Wrap, ...]:
            quotients = quotient_checks(code, inserted)
            return *differences, *quotients, *float_updates(code, (*quotients, *inserted), bit_fields), *other_checks

        mandatory = beside_the_quotients(read_again)
        behind_pointers = (
            None if checks is None else _PointerChecks(checks, beside_the_quotients((*read_again, *checks))) for checks in (pointers, copied_pointers)
        )
        recursion = recursive_code(root, view)
        truth_values, writes, stores = truth_value_checks(code), literal_writes(code), pointer_stores(code)
        optional = (*conversions.checks, *products, *narrowings)
        declared = (*texts.declarations, *accesses_by_the_library.variables)
        statements = (
            *loop_exits(root, view), *block_ends(root, view), *arbitrary_start_values(root), *declared, *assembly_checks(root, view),
            *parameter_copies(root, view), *recursion.statements,
        )
        held = (*called_pointers(code), *recursion.values)
        unions = union_texts(root, view)
        reserved = INSERTED_NAME_RE.search(view)
        if reserved is not None and any((held, mandatory, optional, *truth_values, enum_reads, statements, unions.unions, writes, stores)):
            raise RefusedCode(NAME_IN_USE.format(name=reserved.group()))
        changed = replace(rewrite, operands=casts)
        constants = constant_objects(root, view, self.source)
        return _Insertions(
            changed, held, mandatory, optional, truth_values, enum_reads, statements, accesses, writes, constants, *behind_pointers, stores=stores,
            named_arrays=accesses_by_the_library.arrays, pointed_elements=accesses_by_the_library.elements,
            array_flows=accesses_by_the_library.flows, unions=unions, steps=narrow_steps(code),
        )

    def read(self, text: str, root: dict, tree: Unit, lengths: frozenset[str]) -> ReadUnit:
        whole = self.read_every_function(text, root, tree, lengths)
        if isinstance(whole.checked, str):
            return whole
        root, used = without_unused_library_functions(root, clang_view(text), text)
        return whole if used == text else self.read_every_function(used, root, tree, lengths)

    def read_every_function(self, text: str, root: dict, tree: Unit, lengths: frozenset[str], followed: Collection[str] = ()) -> ReadUnit:
        view, elements = clang_view(text), ElementKinds(names_of_types(root), self.integers)
        try:
            inserted = self.insertions(root, view, elements, followed)
        except RefusedCode as refused:
            return ReadUnit(self.refused(refused, view, text), tree)
        except RecursionError:
            return ReadUnit(self.problem(NESTED_TOO_DEEPLY), tree)
        problem = self.changed_meaning(view, inserted.for_clang)
        member_arrays = elements.in_member_arrays(project_declarations(tree, self.ctx.snapshot_dir), tree.declarations)
        unions = inserted.unions
        tells = WholeProgram(
            member_arrays, literals_behind_pointers(root, view) | inserted.constants.names, writers_used_as_values(root), truth_values_behind_pointers(root),
            *byte_flows(root, is_editable=self.source in self.ctx.spec.sources.editable), array_flows=inserted.array_flows,
            array_lengths=lengths,
            unions_with_pointers=unions.with_pointers, unions_that_start_open=unions.owners.start_open, function_calls=unions.owners.calls,
            owners_of_unions=unions.owners.owners,
        )
        return ReadUnit(problem or text, tree, inserted, tells, partial(self.read_every_function, text, root, tree, lengths))

    def changed_meaning(self, view: str, rewrite: EnumRewrite) -> ToolProblem | None:
        if not rewrite.operands and not rewrite.signed_types:
            return None
        code = self.output(AS_WRITTEN, view, CODE_FLAGS)
        converted = self.output(CONVERTED, rewrite.converted(view), CODE_FLAGS) if rewrite.operands else code
        signed = self.output(WITH_SIGNED_ENUMS, rewrite.with_signed_enums(view), CODE_FLAGS) if rewrite.signed_types else converted
        for module in (code, converted, signed):
            if isinstance(module, ToolProblem):
                return module
        changed = differing_function(code, converted)
        if changed is not None:
            return self.problem(MEANING_CHANGED, function=changed)
        still_read = differing_function(converted, signed, whatever_the_sign=True)
        return None if still_read is None else self.problem(SIGN_STILL_READ, function=still_read)


def operands_converted(
    ctx: BackendContext, limits: Limits, source: str, text: str, directory: Path, run: ClangRunner, checks: Collection[str],
    known_lengths: Lengths = NO_LENGTHS,
) -> ReadUnit:
    unit = _Unit(ctx, limits, source, directory, run, checks)
    requested = [SHORT_ENUM_FLAGS[entry] for entry in ctx.spec.compile.flags if entry in SHORT_ENUM_FLAGS]
    if requested and requested[-1] and may_read_enums_differently(text):
        return ReadUnit(unit.problem(SHORT_ENUMS_PROBLEM))
    directory.mkdir(parents=True, exist_ok=True)
    completed = unit.with_array_lengths(text, known_lengths)
    return ReadUnit(completed) if isinstance(completed, ToolProblem) else unit.read(*completed)


def unit_tree(
    ctx: BackendContext, limits: Limits, source: str, text: str, directory: Path, run: ClangRunner, known_lengths: Lengths = NO_LENGTHS
) -> Unit | ToolProblem:
    directory.mkdir(parents=True, exist_ok=True)
    completed = _Unit(ctx, limits, source, directory, run, ()).with_array_lengths(text, known_lengths)
    return completed if isinstance(completed, ToolProblem) else completed[2]
