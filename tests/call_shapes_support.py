from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping
from pathlib import Path

from check_agreement_support import checked_text, whole_program
from enum_operand_support import SOURCE
from front_end_words_support import run_in

from leanc.backends.cbmc.argv import CHECK_FLAGS, RETAIN_TRIVIAL_CHECKS
from leanc.backends.cbmc.insertions import PointerChecks
from leanc.backends.cbmc.library_models import known_object_model
from leanc.specs.model import MANDATORY_CHECKS
from leanc.toolchain.tools import find_cbmc, find_clang

HEAD = f'# 1 "{SOURCE}"\n'
CHOICE = "int nondet_int(void);\n"
USE_AFTER_RETURN = "stack-use-after-return"
OPTIONS = (
    *(CHECK_FLAGS[check] for check in MANDATORY_CHECKS), RETAIN_TRIVIAL_CHECKS, "--unwind", "9", "--unwinding-assertions",
    "--no-self-loops-to-assumptions",
)
_SHAPE_RE = re.compile(r"\bF(?=_|\b)")
_FAILED_RE = re.compile(r"^\[(?P<function>[\w$]+)\.[\w-]+\.\d+\] line \d+ (?P<text>.*): FAILURE$", re.MULTILINE)


def named(shapes: Mapping[str, str]) -> str:
    return "".join(_SHAPE_RE.sub(f"f_{name}", code) + "\n" for name, code in shapes.items())


def results_of_the_build(directory: Path, types: str, shapes: Mapping[str, str], arguments: Collection[int], *flags: str) -> dict[str, list[str]]:
    cases = " ".join(f'case {index}: printf("%d", f_{name}(atoi(arguments[2]))); break;' for index, name in enumerate(shapes))
    main = f"int main(int count, char **arguments) {{ switch (atoi(arguments[1])) {{ {cases} }} return 0; }}\n"
    (directory / "native.c").write_text(f"#include <stdio.h>\n#include <stdlib.h>\n{types}{named(shapes)}{main}", encoding="utf-8")
    argv = [str(find_clang()), "-w", "-std=gnu17", "-O0", "-g", *flags, "-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-o", "native", "native.c"]
    built = run_in(directory, argv)
    assert built.returncode == 0, built.stderr[:2000]
    found: dict[str, list[str]] = {}
    for index, name in enumerate(shapes):
        runs = [run_in(directory, ["./native", str(index), str(argument)]) for argument in arguments]
        found[name] = [run.stdout if run.returncode == 0 else USE_AFTER_RETURN if USE_AFTER_RETURN in run.stderr else run.stderr for run in runs]
    return found


def converted(directory: Path, text: str, pointers: PointerChecks = PointerChecks.NONE, own_models: Collection[str] = ()) -> str:
    read = checked_text(directory / "project", HEAD + text, ())
    checked = read.with_pointer_checks(pointers)
    assert checked is not None
    return whole_program(checked, own_models) + (known_object_model(pointers, read.tells.literals) if pointers.are_made else "")


def failed_checks(directory: Path, text: str, *options: str) -> set[tuple[str, str]]:
    (directory / "model.i").write_text(text, encoding="utf-8")
    done = run_in(directory, [str(find_cbmc()), "model.i", *(options or OPTIONS)])
    assert "VERIFICATION" in done.stdout, done.stdout[-1500:] + done.stderr[-1500:]
    return {(found["function"], found["text"]) for found in _FAILED_RE.finditer(done.stdout)}


def one_of(calls: Iterable[str]) -> str:
    cases = " ".join(f"case {index}: {{ {call} break; }}" for index, call in enumerate(calls))
    return f"{CHOICE}int main(void) {{ switch (nondet_int()) {{ {cases} }} return 0; }}\n"


def compared(values: Mapping[str, list[str]], arguments: Collection[int]) -> str:
    return one_of(
        f'int r = f_{name}({argument}); __CPROVER_assert(r == {value}, "{name}"); __CPROVER_assert(r != {value}, "{name} is reached");'
        for name, results in values.items() for argument, value in zip(arguments, results, strict=True)
    )


def compared_for_any_argument(values: Mapping[str, list[str]], shown: int) -> str:
    checks = one_of(
        f"static const int t[] = {{{', '.join(results)}}}; int r = f_{name}(n); "
        f'__CPROVER_assert(r == t[n], "{name}"); __CPROVER_assert(n != {shown} || r != t[n], "{name} is reached");'
        for name, results in values.items()
    )
    count = len(next(iter(values.values())))
    return checks.replace("main(void) {", f"main(void) {{ int n = nondet_int(); if (n < 0 || n >= {count}) return 0;")
