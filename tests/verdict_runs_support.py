from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest
from record_layout_support import HARNESS, layout_project

from leanc.backends.cbmc.argv import JSON_OUTPUT, SHOW_BYTE_OPERATIONS, SHOW_POINTS_TO_SETS, SLICE_FORMULA
from leanc.backends.cbmc.listed_blocks import OTHER_SIZE_CHECK
from leanc.backends.cbmc.program_inputs import LIBRARY_UNIT
from leanc.foundation.run_ahead import Command
from leanc.foundation.runner import ProcResult
from leanc.toolchain.context import BackendContext

ALREADY_OVER = 0.001
WIDE, OBJECT_BITS = 20, 9
RIGHT, WRONG = "abc", "abcd"
EVERY_PART = """#include <stdlib.h>
#include <string.h>
#include "w.h"
struct totals { unsigned long sum; unsigned count, last; };
struct summary { unsigned count, last; };
struct entry { char name[4]; unsigned used; };
struct view { char *name; };
unsigned w_tally(const unsigned char *table, size_t count)
{
    union { struct entry *p; unsigned long bits; } from, to;
    struct totals totals = {1, 0, 0};
    struct summary summary = {table[0] % 2u, 0};
    *(struct summary *)((char *)&totals + 4) = summary;
    from.p = calloc((totals.sum >> 32) + 1, sizeof(struct entry));
    if (from.p == NULL) {
        return 0;
    }
    from.p->used = 7;
    to.bits = from.bits;
    struct view view = {to.p[totals.sum >> 32].name};
    strcat(view.name, count > 2 ? "LONGEST" : "a");
    unsigned total = from.p->used;
    free(from.p);
    return total;
}
"""
EVERY_PART_HARNESS = HARNESS.replace("total <= 4u * 255u", "total == 7")
BOUNDS_RE = re.compile(r"--unwind \d+(?: --unwindset \S+)?")
MARKS_OF_A_STEP = {
    "bounds": "--no-assertions",
    "bytes": SHOW_BYTE_OPERATIONS,
    "properties": "--show-properties",
    "paths": "--show-test-suite",
    "coverage": "--cover",
}


def every_part(tmp_path: Path, longest: str = RIGHT) -> BackendContext:
    ctx = layout_project(tmp_path, source=EVERY_PART.replace("LONGEST", longest), harness=EVERY_PART_HARNESS)
    verification = ctx.spec.verification
    verification.unwind, verification.object_bits, verification.coverage = WIDE, OBJECT_BITS, True
    return ctx


def bounds_of(argv: Sequence[str]) -> str:
    found = BOUNDS_RE.search(" ".join(argv))
    return found[0] if found else ""


def has_listed_blocks(argv: Sequence[str]) -> bool:
    return any(unit.endswith(LIBRARY_UNIT) and OTHER_SIZE_CHECK in Path(unit).read_text(encoding="utf-8") for unit in argv)


def step_of(argv: Sequence[str]) -> str | None:
    if "--unwind" not in argv:
        return None
    found = next((name for name, option in MARKS_OF_A_STEP.items() if option in argv), None)
    if found is None and SHOW_POINTS_TO_SETS in argv:
        found = next((mode for mode in ("stores", "pointers") if f"verify_{mode}/" in " ".join(argv)), "verify")
    if found is None:
        found = "sizes" if JSON_OUTPUT not in argv else "sliced" if SLICE_FORMULA in argv else "vacuity"
    return found


Change = Callable[[str, ProcResult], ProcResult]


def recorded_steps(monkeypatch: pytest.MonkeyPatch, change: Change = lambda _, result: result) -> list[tuple[str, bool, Command]]:
    ran, finished = [], Command.result

    def recorded(command: Command, *given) -> ProcResult:
        step = step_of(command.argv)
        if step is None:
            return finished(command, *given)
        ran.append((step, has_listed_blocks(command.argv), command))
        return change(step, finished(command, *given))

    monkeypatch.setattr(Command, "result", recorded)
    return ran
