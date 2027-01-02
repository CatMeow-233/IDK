from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest
from record_layout_support import HARNESS, layout_project

from leanc.backends.cbmc.argv import JSON_OUTPUT, SHOW_BYTE_OPERATIONS, SHOW_POINTS_TO_SETS, SLICE_FORMULA
from leanc.backends.cbmc.known_objects import ONLY_SYMEX
from leanc.backends.cbmc.listed_blocks import OTHER_SIZE_CHECK
from leanc.backends.cbmc.program_inputs import ADDRESS_READS_DIR, LIBRARY_UNIT
from leanc.foundation.run_ahead import Command
from leanc.foundation.runner import ProcResult
from leanc.rules.array_check_functions import ENDS_IF
from leanc.rules.called_pointers import CALLED_POINTER
from leanc.rules.failing_ends import IS_A_SUCCESS
from leanc.rules.inserted_checks import COMMENT_END, COMMENT_START, MISSING_RETURN, OTHER_ARGUMENT, REPORTED_FAILURE
from leanc.rules.library_models import EXACT_QUOTIENTS
from leanc.rules.parameter_copies import GIVEN_PREFIX
from leanc.rules.pointer_differences import LOW
from leanc.rules.skipped_variables import OWN_PREFIX
from leanc.rules.store_places import IS_BEHIND
from leanc.rules.union_arrays import MARK_OF_AN_ADDED_RECORD
from leanc.toolchain.context import BackendContext

ALREADY_OVER = 0.001
WIDE, OBJECT_BITS = 20, 9
RIGHT, WRONG = "abc", "abcd"
EVERY_PART = """#include <math.h>
#include <stdarg.h>
#include <stdlib.h>
#include <string.h>
#include "w.h"
struct totals { unsigned long sum; unsigned count, last; };
struct summary { unsigned count, last; };
struct entry { char name[4]; unsigned used; };
struct view { char *name; };
struct marked { union { unsigned char bytes[4]; unsigned word; } as; char first[4], last[4]; };
typedef unsigned (*w_step)(unsigned);
extern const w_step w_steps[];
static unsigned w_same(unsigned n) { return n; }
static unsigned w_named(unsigned n)
{
    switch (n % 2u) {
    case 0: return 1;
    case 1: return 1;
    }
}
static unsigned w_depth(unsigned n, float part)
{
    unsigned depth = 1;
    if (n == 0) goto end;
    float share = part / 3.0f;
    depth = w_depth(n - 1, part) - w_depth(0, share);
    depth += share * 3.0f;
end:
    return depth;
}
static unsigned w_copied(struct marked mark, short more)
{
    char *at = mark.first, *end = mark.first + 2;
    more++;
    mark.as.bytes[0]--;
    strcpy(mark.last, "b");
    return (unsigned)(at - end + more) + mark.as.word;
}
static unsigned w_listed(struct marked *marks, int count, ...)
{
    va_list list;
    va_start(list, count);
    for (int i = 0; i < count; i++) {
        marks[i].as.word = (unsigned)va_arg(list, int);
        marks[i].first[i] = va_arg(list, double) < INFINITY;
    }
    va_end(list);
    return marks[0].as.word + (unsigned)marks[count - 1].first[count - 1];
}
unsigned w_tally(const unsigned char *table, size_t count)
{
    struct marked marks[2];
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
    short more = 1;
    struct view view = {to.p[totals.sum >> 32].name};
    strcat(view.name, count > 2 ? "LONGEST" : "a");
    unsigned total = w_steps[count & 1u](from.p->used);
    {
        unsigned none = 0, *of = &none;
        total += *of;
    }
    free(from.p);
    return total + w_copied((struct marked){{{1}}, "a", ""}, 1) + w_depth(1, 2.0f) + w_listed(count > 9 ? 0 : marks, 2, more, 1.0f, more, 2.0f) - 5u + w_named(more);
}
const w_step w_steps[] = {w_same, w_same};
"""
EVERY_PART_HARNESS = HARNESS.replace("total <= 4u * 255u", "total == 7").replace("#include <stddef.h>", "#include <stdlib.h>").replace(
    "    return 0;", "    if (total > 9)\n        abort();\n    return total == 7 ? 0 : 3;"
)
BOUNDS_RE = re.compile(r"--unwind \d+(?: --unwindset \S+)?")
MARKS_OF_THE_REPAIRS = (
    CALLED_POINTER, GIVEN_PREFIX, OWN_PREFIX, MARK_OF_AN_ADDED_RECORD, LOW, " += 1)", *EXACT_QUOTIENTS[:1], "w_steps[2]", OTHER_ARGUMENT, "__CPROVER_inff()", MISSING_RETURN, f"(__CPROVER_assert(0, \"{REPORTED_FAILURE}\")", f"{IS_A_SUCCESS}, \"{REPORTED_FAILURE}\"", f"{ENDS_IF}({IS_BEHIND})", f"depth {COMMENT_START}+{COMMENT_END}=",
)
MARKS_OF_A_STEP = {
    "bounds": "--no-assertions",
    "bytes": SHOW_BYTE_OPERATIONS,
    "sets": ONLY_SYMEX,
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
        asks_for_addresses = f"/{ADDRESS_READS_DIR}/" in " ".join(argv)
        found = "sizes" if JSON_OUTPUT not in argv else "sliced" if SLICE_FORMULA in argv else "addresses" if asks_for_addresses else "vacuity"
    return found


def marks_missing_in(argv: Sequence[str]) -> set[str]:
    text = "".join(Path(unit).read_text(encoding="utf-8") for unit in argv if unit.endswith(".i"))
    return {mark for mark in MARKS_OF_THE_REPAIRS if mark not in text}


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
