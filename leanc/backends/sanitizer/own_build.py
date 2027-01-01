from __future__ import annotations

import signal
from pathlib import Path

from leanc.backends.clang import own_flags, own_objects
from leanc.backends.sanitizer.build import INPUT_TYPE_BY_SUFFIX
from leanc.toolchain.context import BackendContext
from leanc.toolchain.cxx import compiler

IN_THE_OWN_BUILD = " in the project's own build"
OWN_BUILD_EXPLANATION = (
    " This program is built with language.standard, compile.flags and compile.defines as they are, without sanitizers and -fno-builtin; the same "
    "input passes in the build with sanitizers. So the source leaves something open that no sanitizer reports (undefined or unspecified behaviour), "
    "or the compiler translates it wrongly with these options: write the code in another way, or change the optimisation level in compile.flags. "
    "tests.memory_mb limits the whole address space of this program, also memory that it reserves and does not use."
)
BUILDS_DISAGREE = "the program as the project builds it (compile.flags as they are, no sanitizers) and the build with sanitizers disagree:"
SAME_INPUT_PASSES = (
    ", which the build with sanitizers passes with the same input: the source leaves something open that no sanitizer reports, or the compiler "
    "translates it wrongly with these options; write the code in another way, or change the optimisation level in compile.flags"
)
LACKS_AN_INSTRUCTION = (
    " This processor may also lack an instruction that an option in compile.flags such as -march allows: leave the option out, or run Lean C on a "
    "processor that has the instruction."
)
NEEDS_MORE_TIME = (
    " Without an optimisation level in compile.flags this program can also be several times slower than the one with sanitizers, which is built "
    "with -O1, and gets {more} times as long: if it is only slow, raise tests.timeout_s."
)
TIMES_AS_LONG_WITHOUT_OPTIMISATION = 6
WITHOUT_WARNINGS = "-w"
MATH_LIBRARY = "-lm"


def own_build_command(ctx: BackendContext, binary: Path, *driver: str) -> list[str]:
    language_driver = compiler(ctx)
    assert language_driver
    objects = [INPUT_TYPE_BY_SUFFIX, *own_objects(ctx)]
    return [language_driver, *own_flags(ctx), WITHOUT_WARNINGS, *driver, *objects, MATH_LIBRARY, "-o", str(binary)]


def explanation_of_the_own_build(ended_with: int | None, *, timed_out: bool = False) -> str:
    more_time = NEEDS_MORE_TIME.format(more=TIMES_AS_LONG_WITHOUT_OPTIMISATION) if timed_out else ""
    return OWN_BUILD_EXPLANATION + (LACKS_AN_INSTRUCTION if ended_with == signal.SIGILL else more_time)
