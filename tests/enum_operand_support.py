from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from cbmc_support import make_cbmc_project

from leanc.backends.cbmc.operand_conversions import operands_converted
from leanc.backends.cbmc.execution import ToolProblem, cbmc_limits
from leanc.foundation.models import Location
from leanc.foundation.runner import Limits, ProcResult
from leanc.foundation.status import Outcome
from leanc.rules.inserted_checks import CHECKED_VALUE, OUTSIDE_THE_ARRAY
from leanc.toolchain.context import BackendContext

TOOL_TIMEOUT_S = 240
SOURCE = "src/impl.c"
TYPES = """
enum plain { A0, A1, ATOP = 0x7fffffff };
enum high { H0, H31 = 0x80000000u };
typedef enum { T0, T1 } named;
typedef enum __attribute__((packed)) { P0, P200 = 200 } byte;
enum __attribute__((packed)) pair { Q0, Q60000 = 60000 };
enum below { BM = -1, B0, B1 };
struct enums { enum plain k : 3; enum high w : 32; enum { I0, I1 } c; enum plain m[2]; };
struct integers { unsigned k : 3; unsigned w : 32; unsigned c; unsigned m[2]; };
unsigned nondet_uint(void);
static const int table[5] = {5, 6, 7, 8, 9}, pairs[2][2] = {{1, 2}, {3, 4}};
"""
ENUM_DECLARATIONS = (
    "enum plain a, b; enum high h; named t; byte p; enum pair q; enum below s; volatile enum plain v; struct enums r; const enum plain *z = &a;"
)
INTEGER_DECLARATIONS = (
    "unsigned a, b; unsigned h; unsigned t; unsigned char p; unsigned short q; int s; volatile unsigned v; struct integers r; "
    "const unsigned *z = &a;"
)
SHARED_DECLARATIONS = "unsigned x, y; int i;"
ENUM_OBJECTS = (
    "enum plain a = (enum plain)x, b = (enum plain)y; enum high h = (enum high)x; named t = (named)x; byte p = (byte)x; "
    "enum pair q = (enum pair)x; enum below s = (enum below)x; volatile enum plain v = (enum plain)x; "
    "struct enums r = {(enum plain)(x & 7), (enum high)x, x, {(enum plain)y, (enum plain)x}}; const enum plain *z = &a;"
)
INTEGER_OBJECTS = (
    "unsigned a = x, b = y; unsigned h = x; unsigned t = x; unsigned char p = x; unsigned short q = x; int s = x; "
    "volatile unsigned v = x; struct integers r = {x & 7, x, x, {y, x}}; const unsigned *z = &a;"
)
USED = "(void)a; (void)b; (void)h; (void)t; (void)p; (void)q; (void)s; (void)v; (void)r; (void)z;"
PROLOGUE = "unsigned x = nondet_uint(), y = nondet_uint(); int i = (int)y;"

OPTIONAL_CHECKS = ("unsigned-overflow", "conversion")

_OUTSIDE = f'"{re.escape(OUTSIDE_THE_ARRAY)}"'
_INDEX_CHECK_RE = re.compile(
    rf"\(\{{ [\w ]+ {CHECKED_VALUE} = \((?P<held>(?:(?!{CHECKED_VALUE}).)*)\); __CPROVER_assert\([^\"]*, {_OUTSIDE}\); {CHECKED_VALUE}; \}}\)"
    rf"|\(__CPROVER_assert\(\((?P<sum>[^\"]*?)\) >= 0 [^\"]*, {_OUTSIDE}\), \((?P=sum)\)\)",
    re.DOTALL,
)
_RESULT_RE = re.compile(r"^\[[^\]]+\] line \d+ (?P<form>form \d+): (?P<verdict>SUCCESS|FAILURE)$", re.MULTILINE)
_OVERFLOW_RE = re.compile(r"^\[form_(?P<form>\d+)\.overflow\.\d+\] line \d+ (?P<kind>.*?) in .*: FAILURE$", re.MULTILINE)


def without_index_checks(text: str) -> str:
    while (shorter := _INDEX_CHECK_RE.sub(lambda check: check["held"] or check["sum"], text)) != text:
        text = shorter
    return text


def is_refused_at(problem: object, line: int, why: str) -> bool:
    return (
        isinstance(problem, ToolProblem)
        and problem.outcome is Outcome.ERROR
        and f": {SOURCE}:{line}: {why}" in problem.summary
        and [found.location for found in problem.diagnostics] == [Location(file=SOURCE, line=line)]
    )


@dataclass(frozen=True)
class Form:
    expression: str
    wrong_as_written: bool = True


def same_value_program(forms: list[Form]) -> str:
    functions = []
    for index, form in enumerate(forms):
        functions.append(
            f"void form_{index}(void) {{ {PROLOGUE} long long with_enums, with_integers;\n"
            f"{{ {ENUM_OBJECTS} {USED} with_enums = ({form.expression}); }}\n"
            f"{{ {INTEGER_OBJECTS} {USED} with_integers = ({form.expression}); }}\n"
            f'__CPROVER_assert(with_enums == with_integers, "form {index}"); }}\n'
        )
    calls = " ".join(f"form_{index}();" for index in range(len(forms)))
    return f"{TYPES}{''.join(functions)}int main(void) {{ {calls} return 0; }}\n"


def checked_program(forms: list[Form], objects: str) -> str:
    functions = "".join(f"void form_{index}(void) {{ long long l = ({form.expression}); }}\n" for index, form in enumerate(forms))
    calls = " ".join(f"if (nondet_uint()) form_{index}();" for index in range(len(forms)))
    return f"{TYPES}{SHARED_DECLARATIONS}\n{objects}\n{functions}int main(void) {{ {calls} return 0; }}\n"


def enum_context(tmp_path: Path, flags: tuple[str, ...] = ()) -> BackendContext:
    return make_cbmc_project(tmp_path, src="add", harness="add_harness", function="add", compile_flags=list(flags))


@dataclass
class DirectRuns:
    ctx: BackendContext
    argvs: list[list[str]]

    def __call__(self, what: str, argv: list[str], limits: Limits) -> ProcResult:
        self.argvs.append(argv)
        return self.ctx.run(argv, limits=limits)


def converted(ctx: BackendContext, text: str, checks: tuple[str, ...] = ()) -> tuple[str | ToolProblem, list[list[str]]]:
    runs = DirectRuns(ctx, [])
    return operands_converted(ctx, cbmc_limits(ctx), SOURCE, text, ctx.build_dir / "enum", runs, checks).text, runs.argvs


def _cbmc_output(directory: Path, text: str, *options: str) -> str:
    unit = directory / "forms.i"
    unit.write_text(text, encoding="utf-8")
    argv = ["cbmc", str(unit), "--unwind", "3", *options]
    done = subprocess.run(argv, capture_output=True, text=True, timeout=TOOL_TIMEOUT_S, check=False)
    assert "VERIFICATION" in done.stdout, done.stdout[-1000:] + done.stderr[-1000:]
    return done.stdout


def refuted_forms(directory: Path, text: str) -> set[int]:
    verdicts = {int(found["form"].split()[1]): found["verdict"] for found in _RESULT_RE.finditer(_cbmc_output(directory, text))}
    assert verdicts
    return {form for form, verdict in verdicts.items() if verdict == "FAILURE"}


def failed_optional_checks(directory: Path, text: str) -> set[tuple[int, str]]:
    output = _cbmc_output(directory, text, "--nondet-static", *(f"--{check}-check" for check in OPTIONAL_CHECKS))
    return {(int(found["form"]), found["kind"]) for found in _OVERFLOW_RE.finditer(output)}
