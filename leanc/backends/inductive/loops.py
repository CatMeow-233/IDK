from __future__ import annotations

import posixpath
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path

from leanc.backends.cbmc.bodiless import bodiless_function, is_modelled_bodiless
from leanc.backends.cbmc.output import only_message_value
from leanc.backends.inductive.problems import BuildProblem, tool_error
from leanc.backends.inductive.steps import ToolSteps
from leanc.toolchain.context import BackendContext
from leanc.toolchain.cprover import CproverTool

DFCC_ENTRY = "main"
DFCC_ARGS = ("--dfcc", DFCC_ENTRY, "--apply-loop-contracts")
SHOW_LOOPS = ("--show-loops", "--json-ui")
LOOPS_KEY = "loops"
BUILTIN_LIBRARY_PREFIX = "<builtin-library-"
RUN_BY_A_CONTRACTED_LOOP = (
    ": a contracted loop of the editable code calls this harness function, and CBMC does not compare what a loop without a contract writes "
    "with the assigns clause; write the function without a loop (`do { ... } while (0)`, also of a macro, is one if it holds break or continue)"
)


NO_CONTRACT_FOR_A_DO_LOOP = (
    ": a do loop cannot carry a contract; write it as a for or while loop (`do { ... } while (0)`, also of a macro, is no loop here unless it "
    "holds break or continue)"
)


@dataclass(frozen=True)
class GotoLoop:
    name: str
    file: str | None
    line: int | None
    function: str | None

    def where(self) -> str:
        return f"{self.file}:{self.line}" if self.file and self.line is not None else (self.file or "?")

    def is_in(self, file: str) -> bool:
        return self.file is not None and posixpath.normpath(self.file) == posixpath.normpath(file)

    def describe(self) -> str:
        return f"{self.where()} (CBMC loop {self.name})"


def goto_instrument_path(ctx: BackendContext) -> str:
    goto_instrument = ctx.tools.goto_instrument
    if not goto_instrument:
        raise ValueError("goto-instrument is not available (ctx.tools.goto_instrument is None)")
    return goto_instrument


def dfcc_argv(ctx: BackendContext, program: Path, output: Path) -> list[str]:
    return [goto_instrument_path(ctx), *DFCC_ARGS, str(program), str(output)]


def show_loops_argv(ctx: BackendContext, program: Path) -> list[str]:
    return [goto_instrument_path(ctx), *SHOW_LOOPS, str(program)]


def _int(value: object) -> int | None:
    return int(value) if isinstance(value, str) and value.isdigit() else None


def _loop(entry: object) -> GotoLoop | None:
    if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
        return None
    location = entry.get("sourceLocation")
    fields = location if isinstance(location, dict) else {}
    file = fields.get("file")
    function = fields.get("function")
    return GotoLoop(
        name=entry["name"],
        file=file if isinstance(file, str) else None,
        line=_int(fields.get("line")),
        function=function if isinstance(function, str) else None,
    )


def parse_loops(stdout: str) -> list[GotoLoop] | str:
    listed = only_message_value(stdout, LOOPS_KEY, list, "the loop list")
    if isinstance(listed, str):
        return listed
    loops = [_loop(entry) for entry in listed]
    if any(loop is None for loop in loops):
        return "a loop entry has no name"
    return [loop for loop in loops if loop is not None]


def residual_loops(loops: list[GotoLoop], harness: str, run_by_contracted_loops: Collection[str]) -> list[GotoLoop]:
    return [
        loop
        for loop in loops
        if not (loop.file or "").startswith(BUILTIN_LIBRARY_PREFIX)
        and (not loop.is_in(harness) or loop.function in run_by_contracted_loops)
    ]


def unmodelled_bodiless(text: str) -> list[str]:
    found: list[str] = []
    for line in text.splitlines():
        function = bodiless_function(line)
        if function is not None and not is_modelled_bodiless(function) and function not in found:
            found.append(function)
    return found


def instrument(steps: ToolSteps, label: str, program: Path, output: Path) -> list[str] | BuildProblem:
    output.unlink(missing_ok=True)
    run = steps.run(CproverTool.GOTO_INSTRUMENT.value, label, dfcc_argv(steps.ctx, program, output))
    problem = steps.exit_problem(run)
    if problem is not None:
        return problem
    if not output.is_file():
        return tool_error(f"inductive step '{label}' wrote no instrumented program")
    return unmodelled_bodiless(run.proc.stdout + "\n" + run.proc.stderr)


def listed_loops(steps: ToolSteps, label: str, program: Path) -> list[GotoLoop] | BuildProblem:
    run = steps.run(CproverTool.GOTO_INSTRUMENT.value, label, show_loops_argv(steps.ctx, program))
    problem = steps.exit_problem(run)
    if problem is not None:
        return problem
    loops = parse_loops(run.proc.stdout)
    if isinstance(loops, str):
        return tool_error(f"inductive step '{label}': {loops}")
    return loops
