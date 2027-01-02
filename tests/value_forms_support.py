from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path

from check_agreement_support import checked_text, whole_program
from enum_operand_support import SOURCE
from front_end_words_support import run_in

from leanc.toolchain.tools import find_cbmc, find_clang

FAILED_FORM_RE = re.compile(r"^\[.*\] line \d+ form (\d+): FAILURE$", re.MULTILINE)
MADE_UP_RE = re.compile(r"^warning: ignoring (\S+)$", re.MULTILINE)
COMPILERS = {
    "clang": ("-O0", "-fsanitize=undefined,float-cast-overflow", "-fno-sanitize-recover=all"), "clang at -O2": ("-O2",),
}


def _functions(forms: Sequence[str]) -> str:
    return "".join(f"static double form_{index}(int i, double d) {{ {form} }}\n" for index, form in enumerate(forms))


def _inputs(inputs: Sequence[tuple[int, float]]) -> str:
    whole, floating = zip(*inputs)
    return f"static const int whole[] = {{{', '.join(map(str, whole))}}}; static const double floating[] = {{{', '.join(value.hex() for value in floating)}}};\n"


def native_values(directory: Path, declarations: str, forms: Sequence[str], inputs: Sequence[tuple[int, float]]) -> list[list[str]]:
    prints = " ".join(f'for (int k = 0; k < {len(inputs)}; k++) printf("%a\\n", form_{index}(whole[k], floating[k]));' for index in range(len(forms)))
    text = f"#include <stdio.h>\n{declarations}{_inputs(inputs)}{_functions(forms)}int main(void) {{ {prints} return 0; }}\n"
    (directory / "native.c").write_text(text, encoding="utf-8")
    seen = set()
    for options in COMPILERS.values():
        built = run_in(directory, [str(find_clang()), "-std=gnu17", "-w", *options, "-o", "native", "native.c", "-lm"])
        assert built.returncode == 0, built.stderr[-1200:]
        ran = run_in(directory, [str(directory / "native")])
        assert ran.returncode == 0, ran.stderr[-1200:]
        seen.add(ran.stdout)
    assert len(seen) == 1, "the results depend on the options of the compiler"
    values = seen.pop().split()
    return [values[start : start + len(inputs)] for start in range(0, len(values), len(inputs))]


def model_program(declarations: str, forms: Sequence[str], inputs: Sequence[tuple[int, float]], values: Sequence[Sequence[str]]) -> str:
    claims = "".join(
        f"static const double value_{index}[] = {{{', '.join(expected)}}};\nstatic void claim_{index}(void) {{ unsigned k = nondet_uint(); "
        f'__CPROVER_assume(k < {len(inputs)}); __CPROVER_assert(form_{index}(whole[k], floating[k]) == value_{index}[k], "form {index}"); }}\n'
        for index, expected in enumerate(values)
    )
    calls = " ".join(f"claim_{index}();" for index in range(len(forms)))
    head = f'# 1 "{SOURCE}"\nunsigned nondet_uint(void);\n'
    return f"{head}{declarations}{_inputs(inputs)}{_functions(forms)}{claims}int main(void) {{ {calls} return 0; }}\n"


def wrong_forms(directory: Path, text: str, forms: Sequence[str]) -> tuple[set[str], set[str], set[str]]:
    (directory / "forms.i").write_text(text, encoding="utf-8")
    done = run_in(directory, [str(find_cbmc()), "forms.i", "--unwind", "9", "--signed-overflow-check"])
    assert "VERIFICATION" in done.stdout, done.stdout[-800:] + done.stderr[-800:]
    failures = set(re.findall(r"^\[.*\] line \d+ (.*): FAILURE$", done.stdout, re.MULTILINE))
    wrong = {forms[int(index)] for index in FAILED_FORM_RE.findall(done.stdout)}
    return wrong, {failure for failure in failures if not failure.startswith("form ")}, set(MADE_UP_RE.findall(done.stderr))


def converted_program(directory: Path, text: str) -> str:
    return whole_program(checked_text(directory / "project", text, ()))
