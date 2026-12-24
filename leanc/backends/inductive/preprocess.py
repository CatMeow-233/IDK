from __future__ import annotations

import os
from dataclasses import dataclass, replace
from enum import Enum

from leanc.backends.approved_view import dependence_diagnostic, text_dependence
from leanc.backends.cbmc.preprocess import (
    CBMC_BANNER_PREFIX, PREFIXED_LITERAL_RULE_ID, PREPROCESSED_TEXT_RULE_ID, output_problem, pinned_build_time, prefixed_literal_problem,
    preprocess_argv, without_banner,
)
from leanc.backends.cbmc.program_inputs import checked_unit_path, converted_unit_path
from leanc.backends.cbmc.shell_text import SHELL_TEXT_RULE_ID, shell_text_problem
from leanc.backends.inductive.problems import BuildProblem, tool_error
from leanc.backends.inductive.steps import ToolSteps
from leanc.lang.c_lexer import CSource
from leanc.rules.preprocessor import has_linemarker_for
from leanc.toolchain.context import BackendContext, leanc_runtime_dir
from leanc.toolchain.cprover import CproverTool

INDUCTIVE_MODELS_FILE = "inductive_models.c"
CHECKED_TEXT_RULE_ID = "checked-text"
CHECKED_TEXT_MISSING = "has no checked text of the cbmc gate to compare with, so its text is not known to be the one compared with clang"
CHECKED_TEXT_DIFFERS = (
    "differs from the text the cbmc gate checked and compared with clang -E (the files the preprocessor can see "
    "changed between the gates), so the inductive gate would check another program"
)
NO_CONVERTED_TEXT = (
    "has no converted text of the cbmc gate, which shows where CBMC computes otherwise than clang, so the inductive gate could compute "
    "differently from the build"
)


class UnitRole(str, Enum):
    MODELS = "models"
    HARNESS = "harness"
    EDITABLE = "editable"


@dataclass(frozen=True)
class PreprocessedUnit:
    role: UnitRole
    source: str
    text: str
    vacuity: bool = False


def inductive_models_path() -> str:
    return os.path.realpath(leanc_runtime_dir() / INDUCTIVE_MODELS_FILE)


def _label(role: UnitRole, source: str, vacuity: bool) -> str:
    shown = os.path.basename(source) if role is UnitRole.MODELS else source
    return f"preprocess {role.value}{' vacuity' if vacuity else ''} {shown}"


def preprocess_unit(
    steps: ToolSteps, role: UnitRole, source: str, *, vacuity: bool = False
) -> PreprocessedUnit | BuildProblem:
    argv = preprocess_argv(steps.ctx, source, vacuity=vacuity)
    shell_text = shell_text_problem(argv)
    if shell_text is not None:
        return tool_error(f"cbmc --preprocess of {source} {shell_text}", rule_id=SHELL_TEXT_RULE_ID)
    run = steps.run(CproverTool.CBMC.value, _label(role, source, vacuity), argv, env_extra=pinned_build_time(steps.ctx))
    problem = steps.exit_problem(run)
    if problem is not None:
        return problem
    rejected = output_problem(run.proc.stdout, run.proc.stderr)
    if rejected is not None:
        return tool_error(f"cbmc --preprocess of {source} {rejected}", rule_id=PREPROCESSED_TEXT_RULE_ID)
    text = without_banner(run.proc.stdout)
    if text is None:
        return tool_error(f"cbmc --preprocess of {source} did not start its output with a '{CBMC_BANNER_PREFIX}' line")
    if not has_linemarker_for(source, text):
        return tool_error(f"cbmc --preprocess output of {source} has no linemarker for {source} itself", rule_id=PREPROCESSED_TEXT_RULE_ID)
    if CSource(text).text != text:
        return tool_error(f"cbmc --preprocess output of {source} still has a line splice", rule_id="line-splice")
    prefixed = prefixed_literal_problem(source, text) if role is not UnitRole.MODELS else None
    if prefixed is not None:
        return tool_error(f"cbmc --preprocess output of {source} {prefixed}", rule_id=PREFIXED_LITERAL_RULE_ID)
    return PreprocessedUnit(role, source, text, vacuity)


def approved_harness_problem(steps: ToolSteps, harness: str, checked: str) -> BuildProblem | None:
    label = f"{_label(UnitRole.HARNESS, harness, False)} without the editable files"
    argv = preprocess_argv(steps.ctx, harness, vacuity=False)
    run = steps.run_approved(CproverTool.CBMC.value, label, argv, env_extra=pinned_build_time(steps.ctx))
    problem = steps.exit_problem(run)
    if problem is not None:
        return problem
    what = f"the text of the inductive harness {harness}"
    dependence = text_dependence(steps.ctx, what, checked, without_banner(run.proc.stdout), run.proc.stderr)
    if dependence is None:
        return None
    return replace(tool_error(dependence), diagnostics=(dependence_diagnostic(CproverTool.CBMC.value, harness, dependence),))


def checked_text_problem(ctx: BackendContext, source: str, text: str) -> BuildProblem | None:
    path = checked_unit_path(ctx, source)
    if path is None or not path.is_file():
        return tool_error(f"cbmc --preprocess output of {source} {CHECKED_TEXT_MISSING}", rule_id=CHECKED_TEXT_RULE_ID)
    if path.read_text(encoding="utf-8") != text:
        return tool_error(f"cbmc --preprocess output of {source} {CHECKED_TEXT_DIFFERS}", rule_id=CHECKED_TEXT_RULE_ID)
    return None


def converted_text(ctx: BackendContext, source: str) -> str | BuildProblem:
    converted = converted_unit_path(ctx, source)
    if converted is None or not converted.is_file():
        return tool_error(f"{source} {NO_CONVERTED_TEXT}", rule_id=CHECKED_TEXT_RULE_ID)
    return converted.read_text(encoding="utf-8")
