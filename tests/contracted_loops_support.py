from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from inductive_build_support import INDUCTIVE_HARNESS, TALLY_SOURCE, tally_context, tally_spec_data

from leanc.backends.cbmc.execution import cbmc_limits
from leanc.backends.cbmc.program_inputs import ProgramInputs, prepare_inputs
from leanc.backends.inductive import run_inductive
from leanc.foundation.models import StageResult
from leanc.toolchain.context import BackendContext

FUNCTION = "int tally_below(const int *a, int n, int x)"
CLAIM = "CLAIM"
HARNESS = f"""#include <assert.h>
#include "leanc.h"
#include "tally.h"
int main(void)
{{
    int a[4], n = nondet_int(), x = nondet_int();
    for (int i = 0; i < 4; i++) a[i] = nondet_int();
    LEANC_ASSUME(1 <= n && n <= 4);
    int c = tally_below(a, n, x);
    LEANC_REACH("end");
    assert({CLAIM});
    return 0;
}}
"""
Loop = tuple[str, list[str], list[str], str]


def entry(source: str, loop: Loop, file: str = TALLY_SOURCE) -> dict[str, Any]:
    head, invariant, assigns, decreases = loop
    [line] = [number for number, text in enumerate(source.split("\n"), start=1) if head in text]
    return {"file": file, "line": line, "invariant": invariant, "assigns": assigns, "decreases": decreases}


def prepared(
    tmp_path: Path, source: str, loops: list[Loop], claim: str, *, harness: str = HARNESS, header: str = "", second: tuple[str, list[Loop]] | None = None,
    unwind: int = 6, more: dict[str, str] | None = None,
) -> BackendContext:
    data = tally_spec_data(("tally_below",), unwind=unwind)
    text = f'#include "tally.h"\n{source}'
    entries = [entry(text, loop) for loop in loops]
    files = {TALLY_SOURCE: text, INDUCTIVE_HARNESS: harness.replace(CLAIM, claim), "include/tally.h": f"#ifndef TALLY_H\n#define TALLY_H\n{header}{FUNCTION};\n#endif\n"}
    if second is not None:
        other, others = f'#include "tally.h"\n{second[0]}', second[1]
        files["src/second.c"] = other
        entries += [entry(other, loop, "src/second.c") for loop in others]
        data["sources"]["editable"].append("src/second.c")
    files |= more or {}
    data["sources"]["editable"] += [file for file in more or {} if file.endswith(".c")]
    ctx = tally_context(tmp_path, data=data, contracts=json.dumps({"loops": entries}), extra=files)
    inputs = prepare_inputs(ctx, cbmc_limits(ctx), [], with_vacuity=False)
    assert isinstance(inputs, ProgramInputs), inputs
    return ctx


def checked(tmp_path: Path, source: str, loops: list[Loop], claim: str, **options: Any) -> StageResult:
    return run_inductive(prepared(tmp_path, source, loops, claim, **options))


def function(body: str) -> str:
    return f"{FUNCTION}\n{{\n{body}\n}}\n"
