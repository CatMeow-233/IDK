from __future__ import annotations

import re
from pathlib import Path

from check_agreement_support import checked_text, whole_program
from enum_operand_support import SOURCE
from library_model_support import run_tool

from leanc.backends.cbmc.execution import ToolProblem
from leanc.foundation.models import Location
from leanc.foundation.status import Outcome
from leanc.toolchain.tools import find_cbmc

STOPS = "cbmc stops"
RIGHT = ("SUCCESS", "FAILURE")
OPTIONS = ("--bounds-check", "--pointer-check", "--unwind", "9", "--unwinding-assertions", "--no-self-loops-to-assumptions")
START = f"""# 1 "{SOURCE}"
typedef unsigned long size_t; void *memcpy(void *, const void *, size_t); size_t strlen(const char *);
unsigned nondet_uint(void); int nondet_int(void);
"""
MAIN = """
int main(void)
{{
    unsigned at = nondet_uint(); int v = nondet_int(); __CPROVER_assume(at < 4);
    {body}
    __CPROVER_assert({right}, "right"); __CPROVER_assert({wrong}, "wrong"); return 0;
}}
"""
_CLAIM_RE = re.compile(r"^\[main\.assertion\.\d+\] line \d+ (right|wrong): (\w+)$", re.MULTILINE)
_BOUND_RE = re.compile(r"^\[.*\] line \d+ (.*upper bound.*): FAILURE$", re.MULTILINE)


def program(declarations: str, body: str, right: str = "1", wrong: str = "0") -> str:
    return f"{START}{declarations}{MAIN.format(body=body, right=right, wrong=wrong)}"


def converted(directory: Path, text: str) -> str:
    return whole_program(checked_text(directory, text, ()))


def cbmc_output(directory: Path, text: str) -> str:
    (directory / "unit.i").write_text(text, encoding="utf-8")
    return run_tool([str(find_cbmc()), "unit.i", *OPTIONS], directory).stdout


def judged(directory: Path, text: str) -> tuple[str, str] | str:
    claims = dict(_CLAIM_RE.findall(cbmc_output(directory, text)))
    return (claims["right"], claims["wrong"]) if claims else STOPS


def bounds_that_fail(directory: Path, text: str) -> list[str]:
    return _BOUND_RE.findall(cbmc_output(directory, text))


def is_misread_at(problem: object, line: int, why: str) -> bool:
    return (
        isinstance(problem, ToolProblem)
        and problem.outcome is Outcome.INCONCLUSIVE
        and f"{SOURCE}:{line}: {why}" in problem.summary
        and [found.location for found in problem.diagnostics] == [Location(file=SOURCE, line=line)]
    )
