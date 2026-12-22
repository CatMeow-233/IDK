from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from leanc.backends.sanitizer.build import BUILD_TOOL, build_command
from leanc.backends.sanitizer.driver_object import DriverObject, driver_object
from leanc.backends.sanitizer.plan import SanitizerPlan
from leanc.foundation.models import ToolInvocation
from leanc.foundation.runner import Limits, ProcResult
from leanc.foundation.status import Outcome
from leanc.toolchain.context import BackendContext
from leanc.toolchain.cxx import compiler

__all__ = ["DriverProgram"]

LINK_STEP = "build"


@dataclass
class DriverProgram:
    ctx: BackendContext
    plan: SanitizerPlan
    rel: str
    binary: Path
    stage: str
    invocations: list[ToolInvocation]
    budget_s: float
    stderr: str = ""
    spent_s: float = 0.0
    driver: DriverObject = field(init=False)

    def __post_init__(self) -> None:
        language_driver = compiler(self.ctx)
        assert language_driver
        self.driver = driver_object(self.ctx, language_driver, self.rel)

    @property
    def argv(self) -> list[str]:
        return build_command(self.ctx, self.binary, self.plan, self.driver.path)

    def run(
        self,
        label: str,
        argv: list[str],
        *,
        env_extra: dict[str, str] | None = None,
        approved_only: Path | None = None,
    ) -> ProcResult:
        limits = Limits(timeout_s=max(0.0, self.budget_s - self.spent_s))
        if approved_only is not None:
            proc = self.ctx.run_approved(argv, limits=limits, env_extra=env_extra, written=approved_only)
        else:
            proc = self.ctx.run(argv, limits=limits, env_extra=env_extra, cwd=Path(os.path.realpath(self.ctx.snapshot_dir)))
        self.spent_s += proc.duration_s
        self.invocations.append(proc.to_invocation(BUILD_TOOL, self.ctx.run_dir, self.ctx.log_name(self.stage, label)))
        return proc

    def build(self) -> ProcResult:
        self.binary.unlink(missing_ok=True)
        proc = self.driver.build(self.run)
        self.stderr = proc.stderr
        if proc.ok:
            proc = self.run(LINK_STEP, self.argv)
            self.stderr += proc.stderr
        return proc

    def trust_problem(self) -> tuple[Outcome, str] | None:
        return self.driver.dependence(self.run)
