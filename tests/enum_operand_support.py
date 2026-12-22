from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from cbmc_support import make_cbmc_project

from leanc.backends.cbmc.enum_conversions import enum_operands_converted
from leanc.backends.cbmc.execution import ToolProblem, cbmc_limits
from leanc.foundation.runner import Limits, ProcResult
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
"""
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
PROLOGUE = "static const int table[5] = {5, 6, 7, 8, 9}; unsigned x = nondet_uint(), y = nondet_uint(); int i = (int)y;"

_RESULT_RE = re.compile(r"^\[[^\]]+\] line \d+ (?P<form>.*): (?P<verdict>SUCCESS|FAILURE)$", re.MULTILINE)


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


def enum_context(tmp_path: Path, flags: tuple[str, ...] = ()) -> BackendContext:
    return make_cbmc_project(tmp_path, src="add", harness="add_harness", function="add", compile_flags=list(flags))


@dataclass
class DirectRuns:
    ctx: BackendContext
    labels: list[str]

    def __call__(self, what: str, argv: list[str], limits: Limits) -> ProcResult:
        self.labels.append(what)
        return self.ctx.run(argv, limits=limits)


def converted(ctx: BackendContext, text: str) -> tuple[str | ToolProblem, list[str]]:
    runs = DirectRuns(ctx, [])
    return enum_operands_converted(ctx, cbmc_limits(ctx), SOURCE, text, ctx.build_dir / "enum", runs), runs.labels


def refuted_forms(directory: Path, text: str) -> set[int]:
    unit = directory / "forms.i"
    unit.write_text(text, encoding="utf-8")
    done = subprocess.run(["cbmc", str(unit), "--unwind", "3"], capture_output=True, text=True, timeout=TOOL_TIMEOUT_S, check=False)
    verdicts = {int(found["form"].split()[1]): found["verdict"] for found in _RESULT_RE.finditer(done.stdout)}
    assert verdicts, done.stdout[-1000:] + done.stderr[-1000:]
    return {form for form, verdict in verdicts.items() if verdict == "FAILURE"}
