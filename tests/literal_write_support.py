from __future__ import annotations

import re
from pathlib import Path

from check_agreement_support import checked_text, whole_program
from enum_operand_support import SOURCE
from front_end_words_support import run_in

from leanc.toolchain.tools import find_cbmc, find_clang

HEAD = f'# 1 "{SOURCE}"\n'


def _program(declared: str, cases: dict[str, str]) -> str:
    functions = "".join(f"static void f_{case}(int k) {{ {body} }}\n" for case, body in cases.items())
    calls = " ".join(f"case {position}: f_{case}(0); break;" for position, case in enumerate(cases))
    return f"{HEAD}{declared}{functions}int main(int argc, char **argv) {{ (void)argv; switch (argc - 1) {{ {calls} }} return 0; }}\n"


def reported(tmp_path: Path, declared: str, cases: dict[str, str], failure: str) -> set[str]:
    checked = whole_program(checked_text(tmp_path / "project", _program(declared, cases), ()))
    (tmp_path / "unit.i").write_text(checked, encoding="utf-8")
    done = run_in(tmp_path, [str(find_cbmc()), "unit.i", "--unwind", "9", "--drop-unused-functions"])
    assert "VERIFICATION" in done.stdout, done.stdout[-800:] + done.stderr[-800:]
    return set(re.findall(rf"^\[(\w+)\.assertion\.\d+\] line \d+ {re.escape(failure)}: FAILURE$", done.stdout, re.MULTILINE))


def exit_codes(tmp_path: Path, declared: str, cases: dict[str, str]) -> dict[str, int]:
    (tmp_path / "unit.c").write_text(_program(declared, cases), encoding="utf-8")
    built = run_in(tmp_path, [str(find_clang()), "-w", "-O0", "-o", "unit", "unit.c"])
    assert built.returncode == 0, built.stderr
    return {case: run_in(tmp_path, ["./unit", *["x"] * position]).returncode for position, case in enumerate(cases)}
