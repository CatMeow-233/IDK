from __future__ import annotations

import os
import posixpath
import re
from collections.abc import Callable
from itertools import zip_longest
from pathlib import Path

from leanc.backends.cbmc.preprocess import pinned_build_time
from leanc.backends.sanitizer.build import BUILD_BUDGET, SAVE_TEMPS_PREFIXES, assertions_kept, instrumented_compile_flags
from leanc.backends.sanitizer.plan import sanitizer_plan
from leanc.backends.switched_assertions import Line, printed_lines, switched_off, without_the_switch
from leanc.foundation.redact import redacted_excerpt
from leanc.foundation.runner import ProcResult
from leanc.foundation.status import Outcome
from leanc.toolchain.context import BackendContext

__all__ = ["DRIVER_ASSERTIONS_RULE_ID", "assertion_problem"]

DRIVER_ASSERTIONS_RULE_ID = "driver-assertions"
HEADER_DIR, HEADER, WITHOUT_THE_SWITCH = "assertions", "assert.h", "without_ndebug"
CHECKED, UNCHECKED = "lean_c_assertion", "lean_c_no_assertion"
ASSERT_HEADER = f"""#undef assert
#ifdef NDEBUG
#define assert(...) {UNCHECKED}(__VA_ARGS__)
#else
#define assert(...) {CHECKED}(__VA_ARGS__)
#endif
"""
WITH_EVERY_DEFINITION = ("-E", "-dD", "-Wno-unused-command-line-argument")
MAX_TEXT_BYTES = 64 << 20
OTHER_MEANING = (
    "compile.defines or compile.flags define NDEBUG, so Lean C builds the test driver {driver} with -UNDEBUG (without it, the assert() calls of "
    "the driver check nothing), and there {place} is another text than in the tested files{because}; no verdict is possible: let the headers not "
    "depend on NDEBUG, or remove NDEBUG from the compile options"
)
MACROS_OF_THE_HEADERS = " (NDEBUG changes the macro(s) {names} of the headers)"
MAX_LISTED_MACROS = 5
A_FAILING_TEST_PASSES = "a failing test could count as passed"
UNREAD = "clang -E of the test driver {driver} to look at its assert() calls did not finish: {why}"
TOO_LONG = f"it printed more than {MAX_TEXT_BYTES >> 20} MiB"
_DEFINITION_RE = re.compile(r"\s*#\s*(?:define|undef)\s+(?P<name>\w+)")


def _without_marks(line: Line) -> Line:
    return line._replace(text=line.text.replace(UNCHECKED, CHECKED))


def _first_difference(tested: list[Line], of_the_driver: list[Line]) -> Line | None:
    pairs = zip_longest(map(_without_marks, tested), map(_without_marks, of_the_driver))
    return next((mine or its for its, mine in pairs if mine is None or its is None or (mine.file, mine.text) != (its.file, its.text)), None)


def _other_meaning(texts: list[list[Line]], own: str) -> tuple[Line, str] | None:
    code: list[dict[bool, list[Line]]] = []
    macros: list[dict[str, list[str]]] = []
    for lines in texts:
        code.append({True: [], False: []})
        macros.append({})
        for line in lines:
            definition = _DEFINITION_RE.match(line.text)
            if definition is None:
                code[-1][line.file == own].append(line)
            elif line.file != own:
                macros[-1].setdefault(definition["name"], []).append(_without_marks(line).text)
    in_a_header = _first_difference(*(lines[False] for lines in code))
    if in_a_header is not None:
        return in_a_header, ""
    tested, of_the_driver = macros
    changed = sorted(name for name in {*tested, *of_the_driver} if tested.get(name) != of_the_driver.get(name))
    in_the_driver = _first_difference(*(lines[True] for lines in code)) if changed else None
    return None if in_the_driver is None else (in_the_driver, MACROS_OF_THE_HEADERS.format(names=", ".join(changed[:MAX_LISTED_MACROS])))


def assertion_problem(
    ctx: BackendContext, compiler: str, driver: str, directory: Path, run: Callable[..., ProcResult]
) -> tuple[Outcome, str] | None:
    kept, switched_on = assertions_kept(ctx), without_the_switch(ctx, driver, directory / WITHOUT_THE_SWITCH)
    if not kept and switched_on is None:
        return None
    header = directory / HEADER_DIR / HEADER
    header.parent.mkdir(parents=True, exist_ok=True)
    header.write_text(ASSERT_HEADER, encoding="utf-8")
    flags = instrumented_compile_flags(ctx, sanitizer_plan(ctx.spec.tests.sanitizers))
    argv = [compiler, *(flag for flag in flags if not flag.startswith(SAVE_TEMPS_PREFIXES)), "-isystem", os.path.realpath(header.parent)]
    texts: list[list[Line]] = []
    for extra, place in (*([((), None)] if kept else []), (kept, None), *([(kept, switched_on)] if switched_on else [])):
        command = [*argv, *extra, *WITH_EVERY_DEFINITION, driver]
        proc = run("assertions of the driver", command, env_extra=pinned_build_time(ctx), cwd=place, max_output_bytes=MAX_TEXT_BYTES)
        if not proc.ok or proc.output_truncated:
            why = BUILD_BUDGET if proc.timed_out else proc.error or (TOO_LONG if proc.output_truncated else redacted_excerpt(proc.stderr))
            return Outcome.TIMEOUT if proc.timed_out else Outcome.ERROR, UNREAD.format(driver=driver, why=why)
        texts.append(printed_lines(proc.stdout))
    other = _other_meaning(texts[:2], posixpath.normpath(driver)) if kept else None
    if other is not None:
        return Outcome.INCONCLUSIVE, OTHER_MEANING.format(driver=driver, place=other[0].place, because=other[1])
    found = switched_off(texts[-2], texts[-1], driver, A_FAILING_TEST_PASSES) if switched_on else None
    return None if found is None else (Outcome.INCONCLUSIVE, found)
