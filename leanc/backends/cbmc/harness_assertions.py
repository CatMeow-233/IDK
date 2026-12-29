from __future__ import annotations

from pathlib import Path

from leanc.backends.cbmc.execution import ToolProblem, auxiliary_run_problem, snapshot_cwd
from leanc.backends.cbmc.harness_view import harness_view_argv
from leanc.backends.cbmc.preprocess import pinned_build_time
from leanc.backends.cbmc.text_agreement import CLANG_TOOL
from leanc.backends.switched_assertions import printed_lines, switched_off, without_the_switch
from leanc.foundation.models import Diagnostic, Location, ToolInvocation
from leanc.foundation.runner import Limits
from leanc.foundation.status import Outcome
from leanc.toolchain.context import BackendContext

__all__ = ["HARNESS_ASSERTIONS_RULE_ID", "switched_off_in_the_harness"]

HARNESS_ASSERTIONS_RULE_ID = "harness-assertions"
WITHOUT_THE_SWITCH = "without_ndebug"
A_WRONG_RESULT_PASSES = "a wrong result could count as verified"


def switched_off_in_the_harness(
    ctx: BackendContext, limits: Limits, stage: str, harness: str, invocations: list[ToolInvocation]
) -> ToolProblem | None:
    switched_on = without_the_switch(ctx, harness, Path(ctx.build_dir) / stage / WITHOUT_THE_SWITCH) if ctx.tools.clang else None
    if switched_on is None:
        return None
    what, texts = f"assertions of the harness {harness}", []
    for cwd in (snapshot_cwd(ctx), switched_on.resolve()):
        proc = ctx.run(harness_view_argv(ctx.tools.clang, ctx, harness), limits=limits, cwd=cwd, env_extra=pinned_build_time(ctx))
        invocations.append(proc.to_invocation(CLANG_TOOL, ctx.run_dir, ctx.log_name(stage, what)))
        problem = auxiliary_run_problem(what, proc, limits)
        if problem is not None:
            return problem
        texts.append(printed_lines(proc.stdout))
    found = switched_off(*texts, harness, A_WRONG_RESULT_PASSES)
    if found is None:
        return None
    diagnostic = Diagnostic(tool=CLANG_TOOL, rule_id=HARNESS_ASSERTIONS_RULE_ID, severity="error", message=found, location=Location(file=harness))
    return ToolProblem(Outcome.INCONCLUSIVE, found, [diagnostic], unit=harness)
