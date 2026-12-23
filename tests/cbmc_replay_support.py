from __future__ import annotations

import json
import stat
from pathlib import Path

from cbmc_support import FIX, make_cbmc_project

from leanc.backends.cbmc.implicit_int import GCC_TOOL
from leanc.backends.cbmc.text_agreement import CLANG_TOOL
from leanc.foundation.models import StageResult, ToolInvocation
from leanc.specs.model import Spec
from leanc.toolchain.context import BackendContext, make_context
from leanc.toolchain.dwarfdump import DWARFDUMP_NAME

VACUITY_FLAG = "-DLEANC_VACUITY_CHECK"
EDITABLE_SOURCE = "src/impl.c"
EXECUTABLE_BITS = stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
DIVERGENCE_PREPROCESS_RUNS = 4
APPROVED_TEXT_RUNS = 1
CLANG_PREPROCESS_RUNS = 2
SYMBOL_TABLE_RUNS = 3
IMPLICIT_INT_RUNS = 2
ASSERTION_LIST_RUNS = 1
DECLARATION_TABLE_RUNS = 1
RECORD_LAYOUT_TOOLS = (CLANG_TOOL, DWARFDUMP_NAME, CLANG_TOOL, CLANG_TOOL, DWARFDUMP_NAME, "cbmc")
RECORD_LAYOUT_RUNS = len(RECORD_LAYOUT_TOOLS)
RECORD_LAYOUT_TABLE_RUN = RECORD_LAYOUT_RUNS - 1
CONSTANT_TOOLS = (CLANG_TOOL, CLANG_TOOL, "cbmc")
MARKED_SOURCE = 'echo "# 1 \\"$last\\""; cat "$last"'
LIST_ASSERTIONS = 'for a in "$@"; do [ "$a" = "--show-properties" ] && { %s; exit 0; }; done\n'
FRONTEND_PASSTHROUGH = (
    'for a in "$@"; do last="$a"; done\n'
    'for a in "$@"; do [ "$a" = "--preprocess" ] && { echo "CBMC version 5.95.1 (cbmc-5.95.1) 64-bit"; '
    f"{MARKED_SOURCE}; exit 0; }}; done\n"
    'for a in "$@"; do [ "$a" = "--show-symbol-table" ] && { echo \'[{"symbolTable": {}}]\'; exit 0; }; done\n'
) + LIST_ASSERTIONS % """echo '[{"properties": []}]'"""
FRONTEND_FLAGS = frozenset({"--preprocess", "--show-symbol-table", "--show-properties"})
VACUITY_RUN_TEST = 'VAC=\nfor a in "$@"; do case "$a" in */cbmc/vacuity/*) VAC=1;; esac; done\n'


def is_frontend_run(invocation: ToolInvocation) -> bool:
    return bool(FRONTEND_FLAGS & set(invocation.argv)) or invocation.tool in (CLANG_TOOL, GCC_TOOL, DWARFDUMP_NAME)


def checking_runs(result: StageResult) -> list[ToolInvocation]:
    return [invocation for invocation in result.invocations if not is_frontend_run(invocation)]


def fixture_messages(name: str) -> list[dict]:
    return json.loads((FIX / "json" / name).read_text())


def write_executable(path: Path, script: str) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n" + script + "\n")
    path.chmod(path.stat().st_mode | EXECUTABLE_BITS)
    return str(path)


def replaying_cbmc(directory: Path, verify: list[dict], vacuity: list[dict], list_assertions: str = "") -> str:
    directory.mkdir(parents=True, exist_ok=True)
    verify_path, vacuity_path = directory / "verify.json", directory / "vacuity.json"
    verify_path.write_text(json.dumps(verify))
    vacuity_path.write_text(json.dumps(vacuity))
    listing = LIST_ASSERTIONS % list_assertions if list_assertions else ""
    return write_executable(
        directory / "cbmc",
        listing + FRONTEND_PASSTHROUGH + VACUITY_RUN_TEST + f'if [ -n "$VAC" ]; then cat {vacuity_path}; else cat {verify_path}; fi',
    )


def project_with_compile(
    tmp_path: Path, *, flags: list[str], defines: list[str] | None = None, source: str | None = None, **project
) -> BackendContext:
    base = make_cbmc_project(tmp_path, **project)
    if source is not None:
        (base.project_root / EDITABLE_SOURCE).write_text(source)
    data = base.spec.model_dump(mode="json")
    data["compile"]["flags"] = flags
    data["compile"]["defines"] = defines or []
    return make_context(Spec.model_validate(data), base.project_root, tmp_path / "run-compile")
