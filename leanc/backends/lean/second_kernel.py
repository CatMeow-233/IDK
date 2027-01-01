from __future__ import annotations

import json
import secrets
from collections.abc import Iterable
from pathlib import Path
from typing import NamedTuple

from leanc.backends.lean.checker import CHECKER_ENVIRONMENT
from leanc.backends.lean.steps import GateAbort, StepRunner, excerpt
from leanc.backends.termination import untrusted_program_terminating_signal
from leanc.foundation.runner import ProcResult

EXPORTER_NAME = "leanexport"
SECOND_KERNEL_NAME = "con-ron"
EXPORT_FILE = "export.ndjson"
WRITE_EXPORT_FILE = ["/bin/sh", "-c", f'exec "$@" > {EXPORT_FILE}', "sh"]
KERNEL_THREADS = 4
REJECTED_EXIT_CODE = 1
NAME_KEY, EXPRESSION_KEY = "in", "ie"
NAME_RECORD, EXPRESSION_RECORD = f'"{NAME_KEY}":'.encode(), f'"{EXPRESSION_KEY}":'.encode()
ANONYMOUS_NAME = 0
CHECK_TAG_BYTES = 8
NO_MESSAGE = "no message"
FIRST_LINE, LAST_LINE = 0, -1
TOOLS_MISSING = f"the Lean toolchain has no {EXPORTER_NAME} or no {SECOND_KERNEL_NAME}"


class LoadedModules(NamedTuple):
    names: list[str]
    dirs: list[Path]


class SecondOpinion(NamedTuple):
    rejection: str | None = None
    not_rechecked: str | None = None

    def details(self) -> dict:
        return {"kernel": SECOND_KERNEL_NAME, "rejection": self.rejection, "not_rechecked": self.not_rechecked}

    def scope(self) -> str:
        if self.not_rechecked is not None:
            return f"NOT re-checked by a second kernel ({self.not_rechecked}), which does not block the pass"
        return (
            f"each proof and every declaration under it re-checked by {SECOND_KERNEL_NAME}, a second kernel that shares no "
            f"code with Lean's (it reads what Lean's own {EXPORTER_NAME} wrote)"
        )


def check_records(export: Iterable[bytes], theorems: list[tuple[str, str]], tag: str) -> list[dict]:
    children: dict[tuple[int, str], int] = {}
    last_name, next_expression = ANONYMOUS_NAME, 0
    for line in export:
        if EXPRESSION_RECORD in line:
            next_expression += 1
        elif NAME_RECORD in line:
            record = json.loads(line)
            last_name = record[NAME_KEY]
            if "str" in record:
                children[record["str"]["pre"], record["str"]["str"]] = last_name

    def constant(dotted: str) -> dict:
        name = ANONYMOUS_NAME
        for part in dotted.split("."):
            if (name, part) not in children:
                raise ValueError(f"{dotted} is not in it")
            name = children[name, part]
        return {"name": name, "us": []}

    records: list[dict] = []
    for index, (statement, proof) in enumerate(theorems):
        check, stated, proved = last_name + 1 + index, next_expression + 2 * index, next_expression + 2 * index + 1
        records += [
            {NAME_KEY: check, "str": {"pre": ANONYMOUS_NAME, "str": f"leanc_check_{tag}_{index}"}},
            {EXPRESSION_KEY: stated, "const": constant(statement)},
            {EXPRESSION_KEY: proved, "const": constant(proof)},
            {"thm": {"name": check, "levelParams": [], "type": stated, "value": proved, "all": [check]}},
        ]
    return records


def _message_line(proc: ProcResult, position: int) -> str:
    lines = (proc.stderr or proc.stdout).strip().splitlines()
    return excerpt(lines[position]) if lines else NO_MESSAGE


def _ending(proc: ProcResult) -> str:
    signal = untrusted_program_terminating_signal(proc)
    return f"signal {signal}" if signal is not None else f"exit code {proc.exit_code}"


def _recheck(runner: StepRunner, work: Path, modules: LoadedModules, theorems: list[tuple[str, str]]) -> SecondOpinion:
    constants = [name for pair in theorems for name in pair]
    proc, _ = runner.run(
        EXPORTER_NAME,
        [*WRITE_EXPORT_FILE, runner.tc.exporter, *modules.names, "--", *constants],
        cwd=work,
        lean_path=modules.dirs,
        ro=modules.dirs,
        rw=[work],
        tool=EXPORTER_NAME,
        extra_env=CHECKER_ENVIRONMENT,
    )
    if proc.exit_code != 0:
        return SecondOpinion(not_rechecked=f"{EXPORTER_NAME} failed, {_ending(proc)}: {_message_line(proc, FIRST_LINE)}")
    export = work / EXPORT_FILE
    try:
        with export.open("rb") as lines:
            records = check_records(lines, theorems, secrets.token_hex(CHECK_TAG_BYTES))
    except ValueError as exc:
        return SecondOpinion(not_rechecked=f"the output of {EXPORTER_NAME} cannot be used: {exc}")
    with export.open("a", encoding="utf-8") as stream:
        stream.writelines(json.dumps(record) + "\n" for record in records)
    proc, _ = runner.run(
        SECOND_KERNEL_NAME,
        [runner.tc.second_kernel, f"--jobs={KERNEL_THREADS}", EXPORT_FILE],
        cwd=work,
        lean_path=[],
        ro=[work],
        rw=[],
        tool=SECOND_KERNEL_NAME,
    )
    if proc.exit_code == REJECTED_EXIT_CODE:
        return SecondOpinion(rejection=_message_line(proc, LAST_LINE))
    if proc.exit_code != 0:
        return SecondOpinion(not_rechecked=f"{SECOND_KERNEL_NAME} gave no verdict, {_ending(proc)}: {_message_line(proc, LAST_LINE)}")
    return SecondOpinion()


def second_opinion(
    runner: StepRunner, work: Path, modules: LoadedModules, theorems: list[tuple[str, str]]
) -> SecondOpinion:
    if not runner.tc.has_second_kernel:
        return SecondOpinion(not_rechecked=TOOLS_MISSING)
    work.mkdir()
    try:
        opinion = _recheck(runner, work, modules, theorems)
    except GateAbort as abort:
        opinion = SecondOpinion(not_rechecked=abort.summary)
    if opinion.rejection is None:
        (work / EXPORT_FILE).unlink(missing_ok=True)
    return opinion
