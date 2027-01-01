from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from leanc.backends.clang import define_args, sandbox_visible_path
from leanc.foundation.models import PolicyViolation, ToolInvocation
from leanc.foundation.redact import redacted_excerpt
from leanc.foundation.runner import Limits, ProcResult
from leanc.foundation.text import safe_name
from leanc.rules.stack_checks import (
    STACK_FRAME_CHECK_FLAGS,
    UNBOUNDED_STACK_CHECK_FLAGS,
    codegen_flags,
    stack_usage_findings,
    stack_usage_path,
    system_includes_as_user_includes,
    unbounded_stack_scan,
)
from leanc.specs.model import Spec
from leanc.toolchain.context import BackendContext

STACK_USAGE_DIR = "stack-usage"
ASSEMBLY_SUFFIX = ".s"
SYNTAX_OUTPUT_SUFFIX = ".syntax"
INCLUDE_FLAG = "-include"
OUTPUT_FLAG = "-o"
ANCHOR_HEADER = "leanc_stack_usage_anchor.h"
ANCHOR_SOURCE = (
    "#pragma clang diagnostic push\n"
    '#pragma clang diagnostic ignored "-Weverything"\n'
    "void __leanc_stack_usage_anchor(void) {}\n"
    "#pragma clang diagnostic pop\n"
)
CLEAN_EXIT_CODE = 0
MAX_UNPARSED_ROWS_SHOWN = 3
NO_STACK_USAGE = "produced no stack usage (compile.flags stop machine-code generation, e.g. -emit-llvm)"


LanguageArgs = Callable[[Spec, list[str]], list[str]]


def _as_given(spec: Spec, include_args: list[str]) -> list[str]:
    return [*codegen_flags(spec.compile.flags), *define_args(spec.compile.defines), *include_args]


def _system_includes_as_user_includes(spec: Spec, include_args: list[str]) -> list[str]:
    split = system_includes_as_user_includes(codegen_flags(spec.compile.flags))
    return [*split.kept, *define_args(spec.compile.defines), *include_args, *split.system_as_user]


def _without_compile_flags(spec: Spec, include_args: list[str]) -> list[str]:
    return [*define_args(spec.compile.defines), *include_args]


@dataclass(frozen=True)
class UnboundedStackScope:
    name: str
    language_args: LanguageArgs
    only_adds_violations: bool

    @property
    def log_label(self) -> str:
        return self.name.replace("_", "-")


COMPILE_FLAGS_AS_GIVEN = UnboundedStackScope("stack", _as_given, only_adds_violations=False)
SYSTEM_INCLUDES_AS_USER_INCLUDES = UnboundedStackScope(
    "stack_user_includes", _system_includes_as_user_includes, only_adds_violations=True
)
WITHOUT_COMPILE_FLAGS = UnboundedStackScope(
    "stack_without_compile_flags", _without_compile_flags, only_adds_violations=False
)
UNBOUNDED_STACK_SCOPES = (COMPILE_FLAGS_AS_GIVEN, SYSTEM_INCLUDES_AS_USER_INCLUDES, WITHOUT_COMPILE_FLAGS)


def _standard_arg(spec: Spec) -> str:
    return f"-std={spec.language.standard}"


def unbounded_stack_argv(
    compiler: str, spec: Spec, include_args: list[str], rel: str, assembly: Path, scope: UnboundedStackScope
) -> list[str]:
    syntax_output = sandbox_visible_path(assembly.with_suffix(SYNTAX_OUTPUT_SUFFIX))
    return [
        compiler,
        _standard_arg(spec),
        *scope.language_args(spec, include_args),
        *UNBOUNDED_STACK_CHECK_FLAGS,
        OUTPUT_FLAG,
        syntax_output,
        rel,
    ]


def stack_frame_argv(compiler: str, spec: Spec, include_args: list[str], rel: str, assembly: Path) -> list[str]:
    return [
        compiler,
        _standard_arg(spec),
        INCLUDE_FLAG,
        sandbox_visible_path(stack_usage_anchor_path(assembly)),
        *_as_given(spec, include_args),
        *STACK_FRAME_CHECK_FLAGS,
        OUTPUT_FLAG,
        sandbox_visible_path(assembly),
        rel,
    ]


def stack_assembly_path(build_dir: Path, rel: str) -> Path:
    return build_dir / STACK_USAGE_DIR / (safe_name(rel) + ASSEMBLY_SUFFIX)


def stack_usage_anchor_path(assembly: Path) -> Path:
    return assembly.parent / ANCHOR_HEADER


@dataclass
class StackCheckOutcome:
    argv: dict[str, list[str]] = field(default_factory=dict)
    violations: list[PolicyViolation] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    timeouts: list[str] = field(default_factory=list)
    invocations: list[ToolInvocation] = field(default_factory=list)


@dataclass(frozen=True)
class StackCheck:
    ctx: BackendContext
    compiler: str
    compiler_name: str
    limits: Limits
    stage: str
    unbounded_reason: str

    def unbounded_argv(self, rel: str) -> dict[str, list[str]]:
        spec, include_args = self.ctx.spec, self.ctx.include_args()
        assembly = stack_assembly_path(self.ctx.build_dir, rel)
        return {
            scope.name: unbounded_stack_argv(self.compiler, spec, include_args, rel, assembly, scope) for scope in UNBOUNDED_STACK_SCOPES
        }

    def start_ahead(self, rel: str) -> None:
        for argv in dict.fromkeys(tuple(argv) for argv in self.unbounded_argv(rel).values()):
            self.ctx.ahead(list(argv), limits=self.limits, cwd=self.ctx.snapshot_dir)

    def run(self, rel: str) -> tuple[StackCheckOutcome, bool]:
        outcome = StackCheckOutcome(argv=self.unbounded_argv(rel))
        assembly = stack_assembly_path(self.ctx.build_dir, rel)
        assembly.parent.mkdir(parents=True, exist_ok=True)
        stack_usage_anchor_path(assembly).write_text(ANCHOR_SOURCE, encoding="utf-8")
        outcome.argv["stack_frames"] = stack_frame_argv(self.compiler, self.ctx.spec, self.ctx.include_args(), rel, assembly)
        checked = []
        finished: dict[tuple[str, ...], ProcResult] = {}
        for scope in UNBOUNDED_STACK_SCOPES:
            command = tuple(outcome.argv[scope.name])
            if command not in finished:
                finished[command] = self.execute(outcome, list(command), rel, scope.log_label)
            checked.append(self.check_unbounded(outcome, rel, scope, finished[command]))
        checked.append(self.check_frames(outcome, rel, assembly))
        return outcome, all(checked)

    def execute(self, outcome: StackCheckOutcome, argv: list[str], rel: str, what: str) -> ProcResult:
        proc = self.ctx.run(argv, limits=self.limits, cwd=self.ctx.snapshot_dir)
        log_name = self.ctx.log_name(self.stage, f"{what}-{rel}")
        outcome.invocations.append(proc.to_invocation(self.compiler_name, self.ctx.run_dir, log_name))
        return proc

    def completed(self, outcome: StackCheckOutcome, proc: ProcResult, rel: str, what: str) -> bool:
        if proc.timed_out:
            outcome.timeouts.append(f"{what} check of {rel} timed out")
        elif proc.error:
            outcome.problems.append(f"{what} check of {rel} failed: {proc.error}")
        return not (proc.timed_out or proc.error)

    def check_unbounded(
        self, outcome: StackCheckOutcome, rel: str, scope: UnboundedStackScope, proc: ProcResult
    ) -> bool:
        if not self.completed(outcome, proc, rel, scope.log_label):
            return False
        scan = unbounded_stack_scan(
            proc.stderr, self.unbounded_reason, project_root=sandbox_visible_path(self.ctx.snapshot_dir)
        )
        outcome.violations += scan.violations
        if scope.only_adds_violations:
            return True
        if proc.exit_code != CLEAN_EXIT_CODE and (proc.exit_code is None or not scan.accounts_for_failure):
            outcome.problems.append(
                f"{scope.log_label} check of {rel} failed (exit {proc.exit_code}): {redacted_excerpt(proc.stderr)}"
            )
            return False
        return True

    def check_frames(self, outcome: StackCheckOutcome, rel: str, assembly: Path) -> bool:
        proc = self.execute(outcome, outcome.argv["stack_frames"], rel, "stack-frame")
        if not self.completed(outcome, proc, rel, "stack-frame"):
            return False
        usage_file = stack_usage_path(assembly)
        if proc.exit_code != CLEAN_EXIT_CODE:
            outcome.problems.append(
                f"stack-frame check of {rel} failed (exit {proc.exit_code}): {redacted_excerpt(proc.stderr)}"
            )
            return False
        if not usage_file.is_file():
            outcome.problems.append(f"stack-frame check of {rel} {NO_STACK_USAGE}: {redacted_excerpt(proc.stderr)}")
            return False
        usage = stack_usage_findings(rel, usage_file.read_text(encoding="utf-8", errors="replace"))
        outcome.violations += usage.violations
        if usage.unparsed:
            outcome.problems.append(
                f"stack-frame check of {rel}: unreadable stack usage rows {usage.unparsed[:MAX_UNPARSED_ROWS_SHOWN]}"
            )
            return False
        return True
