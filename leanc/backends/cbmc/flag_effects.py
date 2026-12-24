from __future__ import annotations

import posixpath
import re
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import zip_longest

from leanc.backends.cbmc.argv import compile_translation
from leanc.backends.cbmc.compile_flags import (
    CompileFlagTranslation,
    flags_without,
    forced_include_reasons,
    normalize_host_architecture,
)
from leanc.backends.cbmc.execution import STAGE, TOOL, ToolProblem, auxiliary_run_problem, snapshot_cwd
from leanc.backends.cbmc.preprocess import pinned_build_time
from leanc.backends.cbmc.program_inputs import ProgramInputs
from leanc.backends.cbmc.text_agreement import CLANG_TOOL, PREPROCESSED_INPUT, Agreement, ClangView, snapshot_file
from leanc.backends.clang import define_args
from leanc.foundation.models import Diagnostic, ToolInvocation
from leanc.foundation.runner import Limits
from leanc.foundation.status import Outcome
from leanc.rules.preprocessor import SYSTEM_HEADER_FLAG, Origin, flagged_linemarker, origin_lines
from leanc.specs.model import Spec
from leanc.specs.unapplied_flags import FlagEffect, flags_with_effect, may_optimise, without_tool_output
from leanc.toolchain.context import BackendContext

__all__ = ["FRONT_END_ARGS", "static_flag_refusal", "unapplied_flag_diagnostic", "unapplied_flags", "unapplied_flags_problem"]

FREESTANDING = "-ffreestanding"
NO_BUILTIN = "-fno-builtin"
PREPROCESS_ARGS = ("-E", "-w")
FRONT_END_ARGS = (
    "-emit-llvm",
    "-S",
    "-Xclang",
    "-disable-llvm-passes",
    "-fembed-bitcode=off",
    "-w",
    "-g0",
    "-fno-unwind-tables",
    "-fno-asynchronous-unwind-tables",
    "-o",
    "-",
)
OUTPUT_HEADS = ('# 1 "', "; ModuleID = ")
FUSED_FEATURES = frozenset({"+fma", "+fma4"})
_TARGET_ATTRIBUTE_RE = re.compile(r' "(?:target-cpu|target-features|tune-cpu)"="[^"]*"')
_TARGET_FEATURES_RE = re.compile(r'"target-features"="([^"]*)"')
_FUSIBLE_OPERATION_RE = re.compile(r'^  [^"\n]*(?:fmuladd\.| contract | fast )', re.MULTILINE)
_OPTIMISER_DECIDED_RE = re.compile(r"#pragma .*\b(?:float_control|loop)\b")
UNKNOWN_EFFECT = (
    "compile.flags {flags} rule out a verified verdict: CBMC is not given them, and they are not on the list of options "
    "known to leave the program CBMC checks equal to the build"
)
OTHER_TEXT = (
    "compile.flags {flags}, which CBMC is not given, change the preprocessed text of the project's own code "
    "({where}): CBMC checked other code than the build (no verified verdict)"
)
OPTIMISER_DECISION = (
    "the optimisation level in compile.flags changes what {word} ({where}) does, and CBMC is not given it: CBMC "
    "checked other code than the build (no verified verdict)"
)
OTHER_PROGRAM = (
    "compile.flags {flags}, which CBMC is not given, change the program clang compiles from {source} (its unoptimised "
    "LLVM IR: type sizes, layouts, macros, calls or floating-point operations): CBMC checked another program than the "
    "build (no verified verdict)"
)
FUSED_OPERATIONS = (
    "compile.flags {flags}, which CBMC is not given, let clang fuse multiplications and additions of {source} into fma "
    "instructions, which round once where CBMC rounds twice (no verified verdict); add -ffp-contract=off, and no pragma that "
    "allows contraction, to keep both roundings"
)
NOT_COMPARED = (
    "compile.flags {flags} are not given to CBMC, and their effect on {source} could not be measured (no verified "
    "verdict): {summary}"
)


def unapplied_flags(translation: CompileFlagTranslation, architecture: str | None) -> tuple[str, ...]:
    return tuple(flag for flag in translation.not_applied_on(architecture) if flag not in translation.forced_includes)


def _unknown_effect(flags: Sequence[str]) -> str | None:
    unknown = flags_with_effect(flags, FlagEffect.UNKNOWN)
    return UNKNOWN_EFFECT.format(flags=", ".join(unknown)) if unknown else None


def static_flag_refusal(spec: Spec) -> str | None:
    if STAGE not in spec.gates:
        return None
    translation = compile_translation(spec)
    unknown = _unknown_effect(unapplied_flags(translation, normalize_host_architecture()))
    return "; ".join(filter(None, [*forced_include_reasons(translation), unknown])) or None


def _project_lines(ctx: BackendContext, preprocessed: str) -> list[tuple[Origin, str]]:
    project_file = snapshot_file(ctx)
    lines = preprocessed.split("\n")
    markers = {marker for line in lines if (marker := flagged_linemarker(line)) is not None}
    project_files = {
        posixpath.normpath(marker.file)
        for marker in markers
        if SYSTEM_HEADER_FLAG not in marker.flags or project_file(marker.file) is not None
    }
    return [
        (origin, line)
        for origin, line in zip(origin_lines(preprocessed), lines)
        if origin is not None and origin.file in project_files and line.strip()
    ]


def _first_difference(built: list[tuple[Origin, str]], checked: list[tuple[Origin, str]]) -> Origin | None:
    for mine, other in zip_longest(built, checked):
        if mine is None or other is None or mine[1] != other[1]:
            return (mine or other)[0]
    return None


def _optimiser_decision(lines: list[tuple[Origin, str]]) -> str | None:
    for origin, line in lines:
        found = _OPTIMISER_DECIDED_RE.search(line)
        if found:
            return OPTIMISER_DECISION.format(word=found.group(), where=f"{origin.file}:{origin.line}")
    return None


@dataclass(frozen=True)
class _Unit:
    ctx: BackendContext
    limits: Limits
    invocations: list[ToolInvocation]
    view: ClangView
    cbmc_text_stands_for_the_source: bool

    @property
    def source(self) -> str:
        return self.view.unit.source

    def output(self, left_out: tuple[str, ...], tool_args: tuple[str, ...]) -> str | ToolProblem:
        spec = self.ctx.spec
        compiles_cbmc_text = self.cbmc_text_stands_for_the_source and tool_args != PREPROCESS_ARGS
        argv = [
            str(self.ctx.tools.clang),
            f"-std={spec.language.standard}",
            *without_tool_output(flags_without(spec.compile.flags, left_out)),
            *define_args(spec.compile.defines),
            *self.ctx.include_args(),
            *tool_args,
            *((*PREPROCESSED_INPUT, str(self.view.unit.ir_input)) if compiles_cbmc_text else (self.source,)),
        ]
        what = " ".join((CLANG_TOOL, tool_args[0], self.source, *(("without", *left_out) if left_out else ())))
        proc = self.ctx.run(argv, limits=self.limits, cwd=snapshot_cwd(self.ctx), env_extra=pinned_build_time(self.ctx))
        self.invocations.append(proc.to_invocation(CLANG_TOOL, self.ctx.run_dir, self.ctx.log_name(STAGE, what)))
        problem = auxiliary_run_problem(what, proc, self.limits)
        if problem is None and not proc.stdout.startswith(OUTPUT_HEADS):
            return ToolProblem(Outcome.ERROR, f"{what} printed neither a preprocessed unit nor an LLVM module")
        return problem or proc.stdout

    def with_and_without(
        self, dropped: tuple[str, ...], tool_args: tuple[str, ...], left_out: tuple[str, ...] = ()
    ) -> tuple[str, str] | ToolProblem:
        kept = self.view.own_text if tool_args == PREPROCESS_ARGS and not left_out else self.output(left_out, tool_args)
        plain = kept if isinstance(kept, ToolProblem) else self.output(left_out + dropped, tool_args)
        if isinstance(plain, ToolProblem):
            outcome = Outcome.TIMEOUT if plain.outcome is Outcome.TIMEOUT else Outcome.INCONCLUSIVE
            reason = NOT_COMPARED.format(flags=", ".join(dropped), source=self.source, summary=plain.summary)
            return ToolProblem(outcome, reason, [unapplied_flag_diagnostic(reason)])
        return kept, plain


def unapplied_flag_diagnostic(reason: str) -> Diagnostic:
    return Diagnostic(tool=TOOL, rule_id="unapplied-flag", severity="warning", message=reason)


def _no_pass(reason: str | None) -> ToolProblem | None:
    return None if reason is None else ToolProblem(Outcome.INCONCLUSIVE, reason, [unapplied_flag_diagnostic(reason)])


def _program_problem(unit: _Unit, measured: tuple[str, ...]) -> ToolProblem | None:
    builtins = (NO_BUILTIN,) if FREESTANDING in measured else ()
    outputs = unit.with_and_without(measured, FRONT_END_ARGS + builtins)
    if isinstance(outputs, ToolProblem):
        return outputs
    built, plain = outputs
    if _TARGET_ATTRIBUTE_RE.sub("", built) != _TARGET_ATTRIBUTE_RE.sub("", plain):
        return _no_pass(OTHER_PROGRAM.format(flags=", ".join(measured), source=unit.source))
    fused = any(FUSED_FEATURES & set(listed.split(",")) for listed in _TARGET_FEATURES_RE.findall(built))
    if fused and _FUSIBLE_OPERATION_RE.search(built):
        return _no_pass(FUSED_OPERATIONS.format(flags=", ".join(measured), source=unit.source))
    return None


def _text_problem(unit: _Unit, macro_flags: tuple[str, ...], measured: tuple[str, ...]) -> ToolProblem | None:
    outputs = unit.with_and_without(macro_flags, PREPROCESS_ARGS, left_out=measured)
    if isinstance(outputs, ToolProblem):
        return outputs
    built, plain = (_project_lines(unit.ctx, text) for text in outputs)
    different = _first_difference(built, plain)
    if different is not None:
        return _no_pass(OTHER_TEXT.format(flags=", ".join(macro_flags), where=f"{different.file}:{different.line}"))
    return _no_pass(_optimiser_decision(built)) if may_optimise(macro_flags) else None


def unapplied_flags_problem(
    ctx: BackendContext, limits: Limits, flags: tuple[str, ...], inputs: ProgramInputs, invocations: list[ToolInvocation]
) -> ToolProblem | None:
    unknown = _unknown_effect(flags)
    if unknown is not None:
        return _no_pass(unknown)
    measured = flags_with_effect(flags, FlagEffect.FRONT_END_OUTPUT)
    macro_flags = flags_with_effect(flags, FlagEffect.MACROS_ONLY)
    agreements = dict(inputs.project_text)
    editable = {source for source, _ in inputs.editable}
    for view in inputs.clang_views:
        if view.unit.source not in editable:
            continue
        unit = _Unit(ctx, limits, invocations, view, agreements[view.unit.source] is Agreement.SAME_IR)
        problem = _program_problem(unit, measured) if measured else None
        if problem is None and macro_flags:
            problem = _text_problem(unit, macro_flags, measured)
        if problem is not None:
            return problem
    return None
