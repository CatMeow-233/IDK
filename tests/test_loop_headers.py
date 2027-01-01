from __future__ import annotations

import re
from itertools import product
from pathlib import Path

import pytest
from clang_tree_support import problems_at_lines
from enum_operand_support import SOURCE, converted, enum_context, is_refused_at
from front_end_words_support import run_in

from leanc.rules.loop_headers import JUMP_OF_ANOTHER_LOOP
from leanc.toolchain.framac import find_framac
from leanc.toolchain.tools import find_cbmc, find_clang

HEAD = f'# 1 "{SOURCE}"\n'
JUMPS = {"break": "if (n++ == k) break;", "continue": "if (n++ == k) continue;"}
JUMP_OF_THE_LOOP = {
    "condition_of_a_while": "while (({ JUMP c++ < 2; })) r += 3;",
    "condition_of_a_for": "for (; ({ JUMP c < 2; }); c++) r += 3;",
    "condition_of_a_for_that_declares": "for (int q = 0; ({ JUMP q < 2; }); q++) r += 3;",
    "step_of_a_for": "for (; c < 2; ({ JUMP c++; })) r += 3;",
    "loop_in_a_switch": "switch (k) { default: while (({ JUMP c++ < 2; })) r += 3; r += 1; }",
    "condition_of_a_branch_in_a_condition": "while (({ if (({ JUMP 1; })) r += 5; c++ < 2; })) r += 3;",
    "condition_of_a_switch_in_a_condition": "while (({ switch (({ JUMP 1; })) { default: r += 5; } c++ < 2; })) r += 3;",
    "start_of_a_for_in_a_condition": "while (({ for (({ JUMP 0; }); c < 1; c++) r += 5; c++ < 2; })) r += 3;",
    "condition_of_a_for_in_a_condition": "while (({ for (; ({ JUMP c < 1; }); c++) r += 5; c++ < 2; })) r += 3;",
}
CONDITION_OF_A_DO = {"condition_of_a_do": "do r += 3; while (({ JUMP c++ < 2; }));"}
BODY_OF_A_SWITCH = {"body_of_a_switch_in_a_condition": "while (({ switch (k) { default: JUMP r += 5; } c++ < 2; })) r += 3;"}
JUMP_READ_THE_SAME_WAY = {
    "body_of_a_while": "while (c++ < 2) { JUMP r += 3; }",
    "body_of_a_do": "do { JUMP r += 3; } while (c++ < 2);",
    "body_of_a_for": "for (; c < 2; c++) { JUMP r += 3; }",
    "start_of_a_for": "for (({ JUMP c = 0; }); c < 2; c++) r += 3;",
    "start_of_a_for_that_declares": "for (int q = ({ JUMP 0; }); q < 2; q++) r += 3;",
    "condition_of_a_switch": "switch (({ JUMP 1; })) { case 1: r += 3; }",
    "condition_of_a_switch_in_a_body": "while (c++ < 2) { switch (({ JUMP 1; })) { case 1: r += 3; } r += 7; }",
    "body_of_a_for_in_a_condition": "while (({ for (; c < 1; c++) { JUMP r += 5; } c++ < 2; })) r += 3;",
    "body_of_a_do_in_a_condition": "while (({ do { JUMP r += 5; } while (0); c++ < 2; })) r += 3;",
}
FORMS = {**JUMP_OF_THE_LOOP, **CONDITION_OF_A_DO, **BODY_OF_A_SWITCH, **JUMP_READ_THE_SAME_WAY}
FAMILY = {f"{form}__{jump}": FORMS[form].replace("JUMP", JUMPS[jump]) for form, jump in product(FORMS, JUMPS)}
MISREAD_BY_CBMC = {
    *(f"{form}__{jump}" for form, jump in product((*JUMP_OF_THE_LOOP, *CONDITION_OF_A_DO), JUMPS)),
    *(f"{form}__continue" for form in BODY_OF_A_SWITCH),
}
RIGHT_IN_FRAMA_C = {"condition_of_a_do__continue"}
INPUTS = 5
RESULT_RE = re.compile(r"line \d+ value (\w+): (SUCCESS|FAILURE)$", re.MULTILINE)


def function(name: str) -> str:
    return f"unsigned f_{name}(int k) {{ unsigned r = 0; int n = 0; for (int i = 0; i < 3; i++) {{ int c = 0; {FAMILY[name]} r = r * 10 + 1; }} return r; }}"


def compiled_values(tmp_path: Path, text: str) -> dict[str, list[str]]:
    calls = " ".join(f'printf("{name}"); for (int k = 0; k < {INPUTS}; k++) printf(" %u", f_{name}(k)); puts("");' for name in FAMILY)
    (tmp_path / "native.c").write_text(f"#include <stdio.h>\n{text}\nint main(void) {{ {calls} return 0; }}\n", encoding="utf-8")
    built = run_in(tmp_path, [str(find_clang()), "-w", "-o", "native", "native.c"])
    assert built.returncode == 0, built.stderr
    return {line.split()[0]: line.split()[1:] for line in run_in(tmp_path, ["./native"]).stdout.splitlines()}


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("name", FAMILY)
def test_a_jump_that_the_verifier_reads_as_one_of_another_loop_is_reported(tmp_path, name):
    text, _ = converted(enum_context(tmp_path), HEAD + function(name))
    assert is_refused_at(text, 1, JUMP_OF_ANOTHER_LOOP) if name in MISREAD_BY_CBMC else isinstance(text, str), text
    gaps = {problem for _, problem in problems_at_lines(tmp_path, function(name))}
    assert (JUMP_OF_ANOTHER_LOOP in gaps) == (name.endswith("__continue") and name in MISREAD_BY_CBMC)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_cbmc_reads_the_jumps_that_are_refused_and_no_others_as_jumps_of_another_loop(tmp_path):
    text = "\n".join(map(function, FAMILY))
    values = compiled_values(tmp_path, text)
    claims = " ".join(f'__CPROVER_assert(f_{name}({k}) == {values[name][k]}, "value {name}");' for name in FAMILY for k in range(INPUTS))
    (tmp_path / "unit.c").write_text(f"{text}\nint main(void) {{ {claims} return 0; }}\n", encoding="utf-8")
    done = run_in(tmp_path, [str(find_cbmc()), "unit.c", "--unwind", "12", "--unwinding-assertions"])
    results = RESULT_RE.findall(done.stdout)
    assert len(results) == len(FAMILY) * INPUTS and done.stdout.count(": FAILURE") == sum(verdict == "FAILURE" for _, verdict in results)
    assert {name for name, verdict in results if verdict == "FAILURE"} == MISREAD_BY_CBMC


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_frama_c_reads_only_continue_as_a_jump_of_another_loop(tmp_path):
    text = "\n".join(map(function, FAMILY))
    (tmp_path / "unit.c").write_text(text, encoding="utf-8")
    done = run_in(tmp_path, [str(find_framac().frama_c), "unit.c", "-print", "-ocode", "printed.c"])
    assert done.returncode == 0, done.stdout
    values = compiled_values(tmp_path, text)
    read = compiled_values(tmp_path, (tmp_path / "printed.c").read_text(encoding="utf-8"))
    assert {name for name in FAMILY if read[name] != values[name]} == {name for name in MISREAD_BY_CBMC if name.endswith("__continue")} - RIGHT_IN_FRAMA_C
