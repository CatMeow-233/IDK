from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

from check_agreement_support import checked_text, whole_program
from library_model_support import run_tool

from leanc.backends.cbmc import operand_conversions
from leanc.backends.cbmc.operand_conversions import WholeProgram
from leanc.rules.union_arrays import UnionTexts
from leanc.toolchain.tools import find_cbmc, find_clang

FUNCTION = "static int case_{number}(unsigned v, int wrong)\n{{\n    {statements}\n    return wrong ? ({wrong}) : ({right});\n}}\n"
NATIVE = "int printf(const char *, ...); int main(void) { unsigned values[] = {0, 1, 2, 77, 255, 4660, 305419896, 4294967295u}; "
SOLVER = "unsigned nondet_uint(void); int main(void) { unsigned v = nondet_uint();\n"
RESULT_RE = re.compile(r"^\[main\.assertion\.\d+\] line \d+ (?P<claim>right|wrong) (?P<number>\d+): (?P<status>SUCCESS|FAILURE)$", re.M)

Cases = Mapping[str, tuple[str, str, str]]


def leave_unions_as_written(monkeypatch) -> None:
    monkeypatch.setattr(operand_conversions, "union_texts", lambda root, text: UnionTexts())


def program(types: str, cases: Cases, main: str) -> str:
    functions = (FUNCTION.format(number=number, statements=case[0], right=case[1], wrong=case[2]) for number, case in enumerate(cases.values()))
    return f"{types}{''.join(functions)}{main}"


def claims(cases: Cases) -> str:
    numbered = [(number, claim, wrong) for number in range(len(cases)) for claim, wrong in (("right", 0), ("wrong", 1))]
    return SOLVER + "".join(f'__CPROVER_assert(case_{number}(v, {wrong}), "{claim} {number}");\n' for number, claim, wrong in numbered) + "return 0; }\n"


def judged(directory: Path, cases: Cases, text: str, *options: str) -> dict[str, tuple[bool, bool]]:
    (directory / "cases.i").write_text(text, encoding="utf-8")
    done = run_tool([str(find_cbmc()), "cases.i", *options], directory)
    held = {(found["claim"], int(found["number"])): found["status"] == "SUCCESS" for found in RESULT_RE.finditer(done.stdout)}
    assert len(held) == 2 * len(cases), done.stdout[-1500:] + done.stderr[-1500:]
    return {name: (held["right", number], held["wrong", number]) for number, name in enumerate(cases)}


def converted(directory: Path, text: str, told: WholeProgram | None = None) -> str:
    read = checked_text(directory, text, ())
    return whole_program(read) if told is None else whole_program(replace(read, tells=told))


def check_the_claims_natively(directory: Path, types: str, cases: Cases) -> None:
    loops = "".join(f"for (int i = 0; i < 8; i++) printf(\"%d %d %d\\n\", {number}, case_{number}(values[i], 0), case_{number}(values[i], 1));\n" for number in range(len(cases)))
    (directory / "native.c").write_text(program(types, cases, f"{NATIVE}{loops}return 0; }}\n"), encoding="utf-8")
    built = run_tool([str(find_clang()), "-w", "-fsanitize=address,undefined", "-fno-sanitize=alignment", "native.c", "-o", "native"], directory)
    assert built.returncode == 0, built.stderr
    told = [tuple(map(int, line.split())) for line in run_tool(["./native"], directory).stdout.splitlines()]
    names = list(cases)
    assert len(told) == 8 * len(cases) and {names[number] for number, right, _ in told if not right} == set()
    assert {names[number] for number, _, wrong in told if not wrong} == set(names)
