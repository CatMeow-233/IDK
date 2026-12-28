from __future__ import annotations

import re
from itertools import product
from pathlib import Path

import pytest
from cbmc_model_text_support import model_texts
from enum_operand_support import SOURCE, converted, enum_context
from front_end_words_support import run_in
from goto_pipeline_support import instrumented, linked
from goto_program_support import Instruction, exits_without_a_jump_to_them, goto_functions, skipped_exits
from record_layout_support import layout_project, tally_source, without_the_operand_conversions

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.library_models import library_models, model_sections
from leanc.backends.cbmc.object_sizes import ObjectSizes
from leanc.foundation.status import Outcome
from leanc.toolchain.tools import find_cbmc, find_clang

HEAD = f'# 1 "{SOURCE}"\n'
LOOPS = {
    "do": "do { EXIT n++; } while (k & 1);",
    "do_with_a_limit": "do { EXIT n++; } while (n < 4 && k & 1);",
    "do_with_a_continue": "do { EXIT n++; if (k & 2) continue; r++; } while (k & 1);",
    "do_without_braces": "do if (n++ < 2) r++; else EXIT while (k & 1);",
    "do_with_an_empty_body": "do ; while (({ EXIT n++; k & 1; }));",
    "do_in_a_do": "do { do { EXIT n++; } while (k & 1); r++; } while (k & 2 && r < 3);",
    "while_with_an_empty_body": "while (({ EXIT n++; k & 1; })) { }",
    "while_with_a_body": "while (n == 0 || k & 1) { EXIT n++; }",
    "while_true": "while (1) { EXIT n++; if (!(k & 1)) break; }",
    "for_ever": "for (;;) { EXIT n++; if (k & 1) continue; break; }",
    "for_with_a_step": "for (; n == 0 || k & 1; n++) { EXIT }",
    "goto_back": "back: EXIT n++; if (k & 1) goto back;",
    "goto_back_out_of_a_do": "back: do { if (r == 1) { r++; goto back; } EXIT n++; r++; } while (k & 1);",
}
NOT_LEFT_BY_A_BREAK = ("do_with_an_empty_body", "while_with_an_empty_body", "goto_back")
LEAVING = {
    "goto": "if (n >= 2) goto out;", "return": "if (n >= 2) return;", "break": "if (n >= 2) break;",
    "goto_of_a_block": "if (n >= 2) { r += 5; goto out; }", "goto_behind_the_loop": "if (n >= 2) goto near;", "sure_goto": "if (n >= 1) goto out;",
}
PLACES = {
    "alone": "LOOP r += 7; near: r++;",
    "last_of_a_block": "if (k & 4) { LOOP } near: r += 2;",
    "last_of_a_case": "switch (k >> 2) { case 0: LOOP case 1: r++; break; default: r = 4; } near: r++;",
    "in_a_loop": "for (; i < 2; i++) { n = 0; LOOP r++; } near: r += 2;",
    "in_a_do": "do { n = 0; LOOP r++; } while (i++ < 1 && k & 4); near: r += 2;",
}
KEPT_AS_WRITTEN = [
    "int f(int k) { int n = 0; while (n < k) n++; for (; n > 2; n--) { k--; } while (1) { if (k < n++) break; } return n; }",
    "int f(int k) { while (({ k--; k > 0; })) k--; while (k++ < 0) { } return k; }",
]
ONLY_WITH_CODE_BEHIND_IT = {"do", "do_with_a_limit", "goto_back", "goto_back_out_of_a_do"}
LOST_AS_WRITTEN = {
    "alone": {*ONLY_WITH_CODE_BEHIND_IT, "do_in_a_do", "do_with_an_empty_body"},
    "last_of_a_block": {"do_in_a_do"},
    "last_of_a_case": {"do_in_a_do"},
    "in_a_loop": {*ONLY_WITH_CODE_BEHIND_IT, "do_in_a_do"},
    "in_a_do": {*ONLY_WITH_CODE_BEHIND_IT, "do_in_a_do"},
}
RESULT_RE = re.compile(r"^\[main\.assertion\.\d+\] line \d+ (value|arrives) (\w+)(?: .*)?: (SUCCESS|FAILURE)$", re.MULTILINE)
NOT_UNWOUND_RE = re.compile(r"unwinding assertion loop \d+: FAILURE")
WRONG_RESULTS = {("value", "FAILURE"), ("arrives", "SUCCESS")}
DO_LOOP_RE = re.compile(r"^\s*do\s*(?:\{|$)", re.MULTILINE)
LIBRARY_DO_LOOPS = {"strcmp", "strncmp", "strcasecmp", "strncasecmp", "strcat", "strcpy"}
CONTRACTED_LOOP = "for (int i = 0; i < k; i++) __CPROVER_assigns(i) __CPROVER_loop_invariant(0 <= i && i <= k) __CPROVER_decreases(k - i) { }"
OWNER_BEHIND_A_LOOP = """static int held;
static void w_wait(unsigned busy, unsigned tries)
{
    do {
        if (tries == 0)
            return;
        tries--;
    } while (busy);
    held = 100000;
}
static int w_owner(unsigned busy)
{
    w_wait(busy, 1);
    return held;
}
"""
INPUTS = 8
CLAIMS = ("k & 1", "!(k & 1)")


def body(loop: str, leaving: str, place: str) -> str:
    return PLACES[place].replace("LOOP", LOOPS[loop].replace("EXIT", LEAVING[leaving]))


FAMILY = {
    f"{loop}__{leaving}__{place}": body(loop, leaving, place)
    for loop, leaving, place in product(LOOPS, LEAVING, PLACES)
    if leaving != "break" or loop not in NOT_LEFT_BY_A_BREAK
}


def definitions(names: list[str]) -> str:
    functions = (f"static void f_{name}(int k, unsigned n, unsigned i) {{ {FAMILY[name]} r = r * 8 + n; out: ; }}\n" for name in names)
    return "".join(["static unsigned r;\n", *functions])


def values_of_the_build(tmp_path: Path, names: list[str]) -> dict[str, list[str]]:
    calls = " ".join(f'printf("{name}"); for (int k = 0; k < {INPUTS}; k++) {{ r = 0; f_{name}(k, 0, 0); printf(" %u", r); }} puts("");' for name in names)
    (tmp_path / "native.c").write_text(f"#include <stdio.h>\n{definitions(names)}int main(void) {{ {calls} return 0; }}\n", encoding="utf-8")
    built = run_in(tmp_path, [str(find_clang()), "-w", "-o", "native", "native.c"])
    assert built.returncode == 0, built.stderr
    return {line.split()[0]: line.split()[1:] for line in run_in(tmp_path, ["./native"]).stdout.splitlines()}


def functions_in(place: str) -> list[str]:
    return [name for name in FAMILY if name.endswith(f"__{place}")]


def program(tmp_path: Path, names: list[str]) -> tuple[str, str]:
    values = values_of_the_build(tmp_path, names)
    arrives = " ".join(f'__CPROVER_assert({claim}, "arrives NAME {claim}");' for claim in CLAIMS)
    cases = " ".join(
        f"case {index}: {{ static const unsigned of[] = {{{', '.join(values[name])}}}; f_{name}(k, 0, 0); "
        f'__CPROVER_assert(r == of[k], "value {name}"); {arrives.replace("NAME", name)} break; }}'
        for index, name in enumerate(names)
    )
    main = f"int nondet_int(void);\nint main(void) {{ int k = nondet_int(); if (k >= 0 && k < {INPUTS}) switch (nondet_int()) {{ {cases} }} return 0; }}\n"
    return definitions(names), main


def differing_functions(tmp_path: Path, text: str) -> set[str]:
    (tmp_path / "unit.i").write_text(text, encoding="utf-8")
    done = run_in(tmp_path, [str(find_cbmc()), "unit.i", "--unwind", "6", "--unwinding-assertions", "--no-self-loops-to-assumptions"])
    results = RESULT_RE.findall(done.stdout)
    assert len(results) == text.count("__CPROVER_assert(") and NOT_UNWOUND_RE.search(done.stdout) is None, done.stdout[-800:]
    return {name for kind, name, verdict in results if (kind, verdict) in WRONG_RESULTS}


def goto_programs(tmp_path: Path, text: str, tool: str = "cbmc") -> dict[str, list[Instruction]]:
    (tmp_path / "unit.c").write_text(text, encoding="utf-8")
    shown = "unit.c"
    if tool != "cbmc":
        instrumented(tmp_path, linked(tmp_path, ["unit.c"]), shown := "dfcc.goto")
    return dict(goto_functions(run_in(tmp_path, [tool, shown, "--show-goto-functions"]).stdout))


def converted_text(tmp_path: Path, text: str) -> str:
    result, _ = converted(enum_context(tmp_path), HEAD + text)
    assert isinstance(result, str), result
    return result


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("place", PLACES)
def test_no_loop_loses_a_path_when_a_jump_out_of_it_becomes_certain(tmp_path, place):
    functions, main = program(tmp_path, functions_in(place))
    as_written = differing_functions(tmp_path, functions + main)
    assert {name.split("__")[0] for name in as_written} == LOST_AS_WRITTEN[place]
    assert as_written <= {name.removeprefix("f_") for name, instructions in goto_programs(tmp_path, functions + main).items() if skipped_exits(instructions)}
    text = converted_text(tmp_path, functions)
    assert differing_functions(tmp_path, text + main) == set()
    assert not any(map(exits_without_a_jump_to_them, goto_programs(tmp_path, text + main).values()))


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("text", KEPT_AS_WRITTEN)
def test_a_loop_whose_exit_cbmc_keeps_is_unchanged(tmp_path, text):
    assert converted_text(tmp_path, text) == HEAD + text


@pytest.mark.usefixtures("needs_cbmc")
def test_no_library_model_of_lean_c_jumps_past_the_exit_of_its_loop(tmp_path):
    objects = ObjectSizes(4, 4, 4, False, False, False)
    models = library_models(model_sections(), set(), malloc_may_fail=True, objects=lambda: objects)
    functions = goto_programs(tmp_path, f"int main(void) {{ return 0; }}\n{models.text}")
    assert set(models.functions) <= set(functions)
    assert {name for name, program in functions.items() if exits_without_a_jump_to_them(program)} == LIBRARY_DO_LOOPS
    assert not any(map(skipped_exits, functions.values()))


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_goto_instrument_keeps_a_jump_to_every_exit(tmp_path):
    functions, main = program(tmp_path, [name for name in functions_in("in_a_loop") if not name.startswith("goto_back_out")])
    main = main.replace("switch (nondet_int())", CONTRACTED_LOOP + " switch (nondet_int())")
    text = converted_text(tmp_path, functions) + main
    as_instrumented = goto_programs(tmp_path, text, "goto-instrument")
    assert set(goto_programs(tmp_path, text)) <= set(as_instrumented)
    assert not any(map(exits_without_a_jump_to_them, as_instrumented.values()))


@pytest.mark.usefixtures("needs_cbmc")
def test_no_library_model_of_cbmc_jumps_past_the_exit_of_its_loop(tmp_path):
    with_a_do_loop = [text for text in model_texts(Path(find_cbmc()).read_bytes()) if DO_LOOP_RE.search(text)]
    assert len(with_a_do_loop) == 6
    for text in with_a_do_loop:
        functions = goto_programs(tmp_path, f"int main(void) {{ return 0; }}\n{text}")
        assert any(map(exits_without_a_jump_to_them, functions.values())) and not any(map(skipped_exits, functions.values()))


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_the_bounded_gate_reads_the_code_behind_a_do_loop(tmp_path, monkeypatch):
    source = tally_source(OWNER_BEHIND_A_LOOP, "w_owner(table[1])")
    assert run_cbmc(layout_project(tmp_path / "read", source=source)).outcome is Outcome.FAIL
    without_the_operand_conversions(monkeypatch)
    assert run_cbmc(layout_project(tmp_path / "as-written", source=source)).outcome is Outcome.PASS
