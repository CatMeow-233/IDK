from __future__ import annotations

import os
import posixpath
from collections.abc import Callable
from itertools import zip_longest
from pathlib import Path

from leanc.backends.cbmc.preprocess import pinned_build_time
from leanc.backends.sanitizer.build import BUILD_BUDGET, SAVE_TEMPS_PREFIXES, assertions_kept, instrumented_compile_flags
from leanc.backends.sanitizer.plan import sanitizer_plan
from leanc.foundation.redact import redacted_excerpt
from leanc.foundation.runner import ProcResult
from leanc.foundation.status import Outcome
from leanc.rules.preprocessor import origin_lines
from leanc.toolchain.context import BackendContext

__all__ = ["DRIVER_ASSERTIONS_RULE_ID", "assertion_problem"]

DRIVER_ASSERTIONS_RULE_ID = "driver-assertions"
SWITCH = "NDEBUG"
HEADER_DIR, HEADER = "assertions", "assert.h"
CHECKED, SWITCHED_OFF = "lean_c_assertion", "lean_c_no_assertion"
ASSERT_HEADER = f"""#undef assert
#ifdef {SWITCH}
#define assert(...) {SWITCHED_OFF}(__VA_ARGS__)
#else
#define assert(...) {CHECKED}(__VA_ARGS__)
#endif
"""
WITH_EVERY_DEFINITION = ("-E", "-dD", "-Wno-unused-command-line-argument")
NO_FILES = ("<built-in>", "<command line>")
OTHER_MEANING = (
    "compile.defines or compile.flags define NDEBUG, so Lean C builds the test driver {driver} with -UNDEBUG (without it, the assert() calls of "
    "the driver check nothing), and there {place} is another text than in the tested files; no verdict is possible: let the headers not depend "
    "on NDEBUG, or remove NDEBUG from the compile options"
)
WITHOUT_ASSERTIONS = (
    "the assert() at {place} checks nothing, because a project file defines NDEBUG before <assert.h> is included, so a failing test would count "
    "as passed; remove that #define, or write #undef NDEBUG before the #include in the driver"
)
UNREAD = "clang -E of the test driver {driver} to look at its assert() calls did not finish: {why}"

Line = tuple[str, int, str]


def _mentions_the_switch(ctx: BackendContext, driver: str) -> bool:
    files = (ctx.snapshot_dir / rel for rel in (driver, *ctx.spec.sources.headers))
    return any(SWITCH.encode() in path.read_bytes() for path in files if path.is_file())


def _lines(printed: str) -> list[Line]:
    placed = zip(printed.split("\n"), origin_lines(printed))
    return [(origin.file, origin.line, text) for text, origin in placed if origin is not None and origin.file not in NO_FILES and text.strip()]


def _place(line: Line) -> str:
    file, number, _ = line
    return f"{file}:{number}"


def _first_difference(tested: list[Line], of_the_driver: list[Line]) -> Line | None:
    pairs = zip_longest(tested, of_the_driver)
    return next((mine or its for its, mine in pairs if mine is None or its is None or (mine[0], mine[2]) != (its[0], its[2])), None)


def assertion_problem(
    ctx: BackendContext, compiler: str, driver: str, directory: Path, run: Callable[..., ProcResult]
) -> tuple[Outcome, str] | None:
    kept = assertions_kept(ctx)
    if not kept and not _mentions_the_switch(ctx, driver):
        return None
    header = directory / HEADER_DIR / HEADER
    header.parent.mkdir(parents=True, exist_ok=True)
    header.write_text(ASSERT_HEADER, encoding="utf-8")
    flags = instrumented_compile_flags(ctx, sanitizer_plan(ctx.spec.tests.sanitizers))
    own = posixpath.normpath(driver)
    texts: list[list[Line]] = []
    for extra in ([[], kept] if kept else [[]]):
        argv = [compiler, *(flag for flag in flags if not flag.startswith(SAVE_TEMPS_PREFIXES)), "-isystem", os.path.realpath(header.parent)]
        proc = run("assertions of the driver", [*argv, *extra, *WITH_EVERY_DEFINITION, driver], env_extra=pinned_build_time(ctx))
        if not proc.ok or proc.output_truncated:
            why = BUILD_BUDGET if proc.timed_out else proc.error or redacted_excerpt(proc.stderr)
            return Outcome.TIMEOUT if proc.timed_out else Outcome.ERROR, UNREAD.format(driver=driver, why=why)
        texts.append(_lines(proc.stdout))
    outside = [[(file, line, text.replace(SWITCHED_OFF, CHECKED)) for file, line, text in lines if file != own] for lines in texts]
    differs = _first_difference(outside[0], outside[-1])
    if differs is not None:
        return Outcome.INCONCLUSIVE, OTHER_MEANING.format(driver=driver, place=_place(differs))
    switched_off = next((line for line in texts[-1] if line[0] == own and SWITCHED_OFF in line[2] and not line[2].startswith("#")), None)
    return None if switched_off is None else (Outcome.INCONCLUSIVE, WITHOUT_ASSERTIONS.format(place=_place(switched_off)))
