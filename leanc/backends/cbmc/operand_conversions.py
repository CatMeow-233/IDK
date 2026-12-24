from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from leanc.backends.cbmc.argv import compile_translation
from leanc.backends.cbmc.compile_flags import CBMC_DEFAULT_MODE, CBMC_PREPROCESSOR_STANDARDS, STANDARD_FLAG_PREFIX
from leanc.backends.cbmc.execution import TOOL, ToolProblem, auxiliary_run_problem
from leanc.backends.cbmc.text_agreement import WHOLE_CODE_FLAGS, snapshot_file
from leanc.backends.clang import sandbox_visible_path
from leanc.backends.syntax_trees import AST_DUMP_FLAGS, project_records, project_unit
from leanc.foundation.models import Diagnostic, Location
from leanc.foundation.runner import Limits, ProcResult
from leanc.foundation.status import Outcome
from leanc.rules.address_values import refuse_address_values
from leanc.rules.array_sizes import refuse_code_in_array_sizes
from leanc.rules.bit_field_operands import bit_field_casts
from leanc.rules.clang_nodes import Unit
from leanc.rules.clang_tree import RefusedCode, Wrap, integer_types, parsed_tree, typedefs_of, wrapped
from leanc.rules.constant_values import EvaluatedCode
from leanc.rules.enum_operands import FILE_SCOPE, EnumRewrite, clang_view, differing_function, enum_rewrite, may_read_enums_differently
from leanc.rules.float_conversions import float_to_integer_checks
from leanc.rules.float_quotients import quotient_checks
from leanc.rules.initialisers import refuse_misread_initialisers
from leanc.rules.member_arrays import ElementKinds, PointerAccess, pointer_accesses
from leanc.rules.object_lifetimes import block_ends, refuse_outliving_temporaries
from leanc.rules.overflow_builtins import refuse_inexact_overflow_checks
from leanc.rules.preprocessor import origin_lines
from leanc.rules.unprototyped_calls import refuse_unprototyped_calls
from leanc.rules.writable_literals import refuse_writable_literals
from leanc.specs.compile_options import CharSignedness, is_char_signedness_option, requested_char_signedness
from leanc.specs.unapplied_flags import without_tool_output
from leanc.toolchain.context import BackendContext

__all__ = ["NO_OPERAND_AGREEMENT", "OPERAND_RULE_ID", "ClangRunner", "ReadUnit", "operands_converted", "unit_tree"]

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


@dataclass(frozen=True)
class ReadUnit:
    checked: str | ToolProblem
    tree: Unit | None = None
    inserted: tuple[Wrap, ...] = ()
    accesses: tuple[PointerAccess, ...] = ()
    member_arrays: frozenset[str] = frozenset()

    @property
    def text(self) -> str | ToolProblem:
        return self.text_beside(self.member_arrays)

    def text_beside(self, member_arrays: frozenset[str]) -> str | ToolProblem:
        if isinstance(self.checked, ToolProblem):
            return self.checked
        exact = tuple(access.exact for access in self.accesses if not access.kinds.isdisjoint(member_arrays))
        return wrapped(self.checked, (*self.inserted, *exact))


@dataclass(frozen=True)
class _Unit:
    ctx: BackendContext
    limits: Limits
    source: str
    directory: Path
    run: ClangRunner

    def refused(self, code: RefusedCode, view: str, text: str) -> ToolProblem:
        if code.offset is None:
            return self.problem(str(code))
        origin = origin_lines(text)[view.encode("utf-8").count(b"\n", 0, code.offset)]
        if origin is None:
            return self.problem(str(code))
        place = Location(file=snapshot_file(self.ctx)(origin.file) or origin.file, line=origin.line)
        return self.problem(f"{place.short()}: {code}", place=place)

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

    def converted(self, text: str, root: dict, tree: Unit) -> ReadUnit:
        view = clang_view(text)
        integers = integer_types(char_is_unsigned=requested_char_signedness(self.ctx.spec.compile.flags) is CharSignedness.UNSIGNED)
        try:
            refuse_code_in_array_sizes(root)
            refuse_misread_initialisers(root, view)
            refuse_inexact_overflow_checks(root, view, integers)
            refuse_address_values(root, view)
            refuse_unprototyped_calls(root, view)
            refuse_outliving_temporaries(root, view)
            refuse_writable_literals(root, view)
            rewrite = enum_rewrite(root, view).with_casts(bit_field_casts(root, view))
            code = EvaluatedCode.of(root, view, integers)
            elements = ElementKinds(typedefs_of(root), integers)
            accesses = pointer_accesses(code, elements)
            quotients = quotient_checks(code, (*rewrite.operands, *(access.exact for access in accesses)))
            checks = (*float_to_integer_checks(root, view, integers), *quotients)
            inserted = (*rewrite.operands, *checks, *block_ends(root, view))
        except RefusedCode as refused:
            return ReadUnit(self.refused(refused, view, text), tree)
        except RecursionError:
            return ReadUnit(self.problem(NESTED_TOO_DEEPLY), tree)
        problem = self.changed_meaning(view, rewrite.with_casts(tuple(Wrap(check.begin, check.end, "(", ")") for check in checks)))
        member_arrays = elements.in_member_arrays(project_records(tree, self.ctx.snapshot_dir))
        return ReadUnit(problem or text, tree, inserted, accesses, member_arrays)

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
    ctx: BackendContext, limits: Limits, source: str, text: str, directory: Path, run: ClangRunner
) -> ReadUnit:
    unit = _Unit(ctx, limits, source, directory, run)
    requested = [SHORT_ENUM_FLAGS[entry] for entry in ctx.spec.compile.flags if entry in SHORT_ENUM_FLAGS]
    if requested and requested[-1] and may_read_enums_differently(text):
        return ReadUnit(unit.problem(SHORT_ENUMS_PROBLEM))
    directory.mkdir(parents=True, exist_ok=True)
    syntax = unit.syntax(text)
    if isinstance(syntax, ToolProblem):
        return ReadUnit(syntax)
    root, tree = syntax
    return unit.converted(text, root, tree)


def unit_tree(
    ctx: BackendContext, limits: Limits, source: str, text: str, directory: Path, run: ClangRunner
) -> Unit | ToolProblem:
    directory.mkdir(parents=True, exist_ok=True)
    syntax = _Unit(ctx, limits, source, directory, run).syntax(text)
    return syntax if isinstance(syntax, ToolProblem) else syntax[1]
