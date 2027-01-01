from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from pathlib import Path

from leanc.backends.approved_view import APPROVED_FILE_PROBLEMS, EDITABLE_DEPENDENCE_RULE_ID
from leanc.backends.clang import compiles_of_missing_objects
from leanc.backends.sanitizer.build import (
    BUILD_TOOL,
    INPUT_TYPE_BY_SUFFIX,
    assertions_kept,
    bindings_are_checked,
    build_command,
    link_map_path,
)
from leanc.backends.sanitizer.driver_assertions import DRIVER_ASSERTIONS_RULE_ID, assertion_problem
from leanc.backends.sanitizer.driver_object import DriverObject, driver_object
from leanc.backends.sanitizer.link_evidence import driver_bindings, linker_script, parse_link_map
from leanc.backends.sanitizer.own_build import own_build_command
from leanc.backends.sanitizer.plan import SanitizerPlan, sanitizer_env
from leanc.foundation.models import Diagnostic, Location, ToolInvocation
from leanc.foundation.runner import Limits, ProcResult
from leanc.foundation.status import Outcome
from leanc.toolchain.context import BackendContext
from leanc.toolchain.cxx import compiler

__all__ = ["DRIVER_BINDINGS_RULE_ID", "DriverProgram"]

DRIVER_BINDINGS_RULE_ID = "driver-bindings"
LINK_STEP = "build"
OWN_BUILD_STEP = "own build"
OWN_BUILD_DIR = "own_build"
NOT_CHECKED = "not checked: Lean C compares the driver's definitions with the link map only for C programs on Linux"
NO_EVIDENCE = "it cannot be shown that the approved driver keeps its own definitions in the linked program"
NO_LINK_MAP = (
    "the linker wrote no link map Lean C can read (it reads GNU ld's; remove a -fuse-ld option that names another linker, or "
    "add -fuse-ld=bfd when clang's own default is another one)"
)
NO_SYMBOLS = "Lean C cannot read the symbols of the driver object (nm / llvm-nm missing or failed)"
SCRIPT_REFUSED = (
    "a linker script can bind, blank or drop definitions of the driver and of the sanitizer runtime in ways the link map does "
    "not show, so no verdict is possible; remove the -T options and the text libraries that hold more than INPUT and GROUP"
)
CONSEQUENCE = (
    "the tests could then compare the editable code with itself or run other code in its place, so no verdict is possible; "
    "rename the name in the approved files, or remove the library that defines it from compile.flags"
)


@dataclass
class DriverProgram:
    ctx: BackendContext
    plan: SanitizerPlan
    rel: str
    binary: Path
    stage: str
    invocations: list[ToolInvocation]
    budget_s: float
    details: dict
    stderr: str = ""
    spent_s: float = 0.0
    binding_problem: tuple[Outcome, str] | None = None
    own_build_has_the_runtime: bool = False
    driver: DriverObject = field(init=False)

    def __post_init__(self) -> None:
        language_driver = compiler(self.ctx)
        assert language_driver
        self.driver = driver_object(self.ctx, language_driver, self.rel)
        self.own_binary.parent.mkdir(exist_ok=True)

    @property
    def argv(self) -> list[str]:
        return build_command(self.ctx, self.binary, self.plan, self.driver.path)

    def run(
        self,
        label: str,
        argv: list[str],
        *,
        tool: str = BUILD_TOOL,
        env_extra: dict[str, str] | None = None,
        approved_only: Path | None = None,
        cwd: Path | None = None,
        max_output_bytes: int = Limits.max_output_bytes,
        outputs: tuple[str, ...] = (),
    ) -> ProcResult:
        limits = Limits(timeout_s=max(0.0, self.budget_s - self.spent_s), max_output_bytes=max_output_bytes)
        if approved_only is not None:
            proc = self.ctx.run_approved(argv, limits=limits, env_extra=env_extra, written=approved_only)
        else:
            directory = Path(os.path.realpath(cwd or self.ctx.snapshot_dir))
            proc = self.ctx.run(argv, limits=limits, env_extra=env_extra, cwd=directory, outputs=outputs)
        self.spent_s += proc.duration_s
        self.invocations.append(proc.to_invocation(tool, self.ctx.run_dir, self.ctx.log_name(self.stage, label)))
        return proc

    def build(self) -> ProcResult:
        self.binary.unlink(missing_ok=True)
        link_map_path(self.binary).unlink(missing_ok=True)
        proc = self.driver.build(self.run)
        self.stderr = proc.stderr
        if proc.ok:
            proc = self.run(LINK_STEP, self.argv)
            self.stderr += proc.stderr
        if proc.ok:
            self.binding_problem = self._checked_bindings()
        return proc

    @property
    def own_binary(self) -> Path:
        return self.binary.parent / OWN_BUILD_DIR / self.binary.name

    @property
    def own_build_argv(self) -> list[str]:
        driver = [*assertions_kept(self.ctx), f"-I{os.path.realpath(self.ctx.include_dir)}", self.rel]
        return own_build_command(self.ctx, self.own_binary, *driver)

    def start_own_build(self) -> None:
        if not compiles_of_missing_objects(self.ctx):
            limits, outputs = Limits(timeout_s=self.budget_s), (str(self.own_binary),)
            self.ctx.ahead(self.own_build_argv, limits=limits, cwd=Path(os.path.realpath(self.ctx.snapshot_dir)), outputs=outputs)

    def build_as_the_project_does(self) -> ProcResult:
        for argv in compiles_of_missing_objects(self.ctx):
            self.run(OWN_BUILD_STEP, argv)
        outputs = (str(self.own_binary),)
        proc = self.run(OWN_BUILD_STEP, self.own_build_argv, outputs=outputs)
        if proc.ok or proc.timed_out or not self.plan.compile_flags:
            return proc
        self.own_build_has_the_runtime = True
        driver = [*self.plan.compile_flags, INPUT_TYPE_BY_SUFFIX, os.path.realpath(self.driver.path)]
        return self.run(OWN_BUILD_STEP, own_build_command(self.ctx, self.own_binary, *driver), outputs=outputs)

    def environment_of_the_own_build(self, symbolizer: str | None) -> tuple[dict[str, str], int | None]:
        plan, memory_mb = replace(self.plan, detect_leaks=False), self.ctx.spec.tests.memory_mb
        has_a_shadow = self.own_build_has_the_runtime and plan.uses_shadow_runtime
        return sanitizer_env(plan, memory_mb, symbolizer), None if has_a_shadow else memory_mb

    def assertion_problem(self, diagnostics: list[Diagnostic]) -> tuple[Outcome, str] | None:
        problem = assertion_problem(self.ctx, self.driver.compiler, self.rel, self.driver.directory, self.run)
        return self._reported(problem, DRIVER_ASSERTIONS_RULE_ID, diagnostics)

    def trust_problem(self, diagnostics: list[Diagnostic]) -> tuple[Outcome, str] | None:
        problem = self.binding_problem or self.driver.dependence(self.run)
        return self._reported(problem, EDITABLE_DEPENDENCE_RULE_ID if self.binding_problem is None else DRIVER_BINDINGS_RULE_ID, diagnostics)

    def _reported(self, problem: tuple[Outcome, str] | None, rule_id: str, diagnostics: list[Diagnostic]) -> tuple[Outcome, str] | None:
        if problem is not None and problem[0] is not Outcome.TIMEOUT:
            location = Location(file=self.rel)
            diagnostics.append(Diagnostic(tool=BUILD_TOOL, rule_id=rule_id, severity="error", message=problem[1], location=location))
            self.details.setdefault(APPROVED_FILE_PROBLEMS, []).append(problem[1])
        return problem

    def _checked_bindings(self) -> tuple[Outcome, str] | None:
        if not bindings_are_checked(self.ctx):
            self.details["driver_bindings"] = NOT_CHECKED
            return None
        symbols = self.driver.symbols or self.driver.read_symbols(self.run)
        if symbols is None:
            return Outcome.ERROR, f"{NO_SYMBOLS}: {NO_EVIDENCE}"
        map_path = link_map_path(self.binary)
        text = map_path.read_text(encoding="utf-8", errors="replace") if map_path.is_file() else ""
        link_map = parse_link_map(text, os.path.realpath(self.driver.path), self.ctx.spec.sources.editable)
        if link_map is None:
            return Outcome.ERROR, f"{NO_LINK_MAP}: {NO_EVIDENCE}"
        script = linker_script(self.ctx.spec.compile.flags, link_map, self.ctx.snapshot_dir)
        if script is not None:
            return Outcome.ERROR, f"compile.flags changes the linker script of {self.rel}'s program ({script}): {SCRIPT_REFUSED}"
        roots = [os.path.realpath(path) for path in (self.ctx.project_root, self.ctx.run_dir)]
        bindings = driver_bindings(link_map, symbols, roots)
        self.details["driver_bindings"] = {"definitions": len(symbols.placed), "replaced": dict(bindings.replaced)}
        if bindings.refused is None:
            return None
        return Outcome.ERROR, f"the linked program does not use {self.rel}'s own definition of {bindings.refused}: {CONSEQUENCE}"
