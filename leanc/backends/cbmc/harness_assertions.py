from __future__ import annotations

from pathlib import Path

from leanc.backends.cbmc.execution import ToolProblem, auxiliary_run_problem, snapshot_cwd
from leanc.backends.cbmc.harness_view import harness_view_argv
from leanc.backends.cbmc.text_agreement import CLANG_TOOL
from leanc.backends.switched_assertions import marked_assertions, printed_lines, spells_the_switch, switched_off_assertion
from leanc.foundation.models import Diagnostic, Location, ToolInvocation
from leanc.foundation.runner import Limits
from leanc.foundation.status import Outcome
from leanc.toolchain.context import BackendContext

__all__ = ["HARNESS_ASSERTIONS_RULE_ID", "switched_off_in_the_harness"]

HARNESS_ASSERTIONS_RULE_ID = "harness-assertions"
CBMC_NEVER_GETS_IT = "CBMC never gets it, and a wrong result would count as verified"


def switched_off_in_the_harness(
    ctx: BackendContext, limits: Limits, stage: str, harness: str, invocations: list[ToolInvocation]
) -> ToolProblem | None:
    if not spells_the_switch(ctx, harness) or not ctx.tools.clang:
        return None
    what = f"assertions of the harness {harness}"
    directory = Path(ctx.build_dir) / stage
    *options, preprocess_only, source = harness_view_argv(ctx.tools.clang, ctx, harness)
    proc = ctx.run([*options, *marked_assertions(directory), preprocess_only, source], limits=limits, cwd=snapshot_cwd(ctx))
    invocations.append(proc.to_invocation(CLANG_TOOL, ctx.run_dir, ctx.log_name(stage, what)))
    problem = auxiliary_run_problem(what, proc, limits)
    if problem is not None:
        return problem
    found = switched_off_assertion(printed_lines(proc.stdout), harness, CBMC_NEVER_GETS_IT)
    if found is None:
        return None
    diagnostic = Diagnostic(tool=CLANG_TOOL, rule_id=HARNESS_ASSERTIONS_RULE_ID, severity="error", message=found, location=Location(file=harness))
    return ToolProblem(Outcome.INCONCLUSIVE, found, [diagnostic], unit=harness)
