from __future__ import annotations

import re
from pathlib import Path

import pytest
from check_agreement_support import checked_text, whole_program
from enum_operand_support import SOURCE
from front_end_words_support import run_in
from inductive_build_support import RETURN_ONLY, SCANNED, scanned_inductively
from record_layout_support import HEADER_FILE, PLAIN_HEADER, layout_project, tally_source, without_the_operand_conversions

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.findings import HOW_TO_STAY_WITHIN_THE_LIMIT
from leanc.foundation.status import Outcome
from leanc.rules.assembly import LEFT_OUT_BY_CBMC
from leanc.toolchain.tools import find_cbmc, find_clang

INPUTS = 4096
HEAD = f"""# 1 "{SOURCE}"
int printf(const char *, ...);
struct s {{ int m; }};
static int next(int *p) {{ return ++*p; }}
"""
STATE = "int x = k * 3 + 1, y = 7, t[2] = {k, 1}, *p = &x; struct s made = {k}, *q = &made;"
RESULT = "return x * 31 + y * 7 + t[0] * 5 + t[1] + made.m;"
CHANGING = {
    "adds": '__asm__("addl $4, %0" : "+r"(x));',
    "swaps": '__asm__("bswap %0" : "=r"(x) : "0"(x));',
    "copies": '__asm__("" : "=r"(y) : "0"(x));',
    "gives_a_register_that_nothing_set": '__asm__("" : "=r"(y));',
    "copies_beside_a_kept_value": '__asm__("" : "+r"(x), "=a"(y) : "a"(k));',
    "writes_behind_a_pointer": '__asm__ volatile("movl $9, (%0)" : : "r"(p) : "memory");',
    "steps_an_operand": '__asm__ volatile("" : : "r"(x++));',
    "calls_in_an_operand": '__asm__ volatile("" ::"r"(next(&y)));',
    "assigns_in_an_operand": '__asm__ volatile("" : : "r"(y = k));',
    "inside_an_expression": 'x = ({ int r; __asm__("bswap %0" : "=r"(r) : "0"(x)); r; });',
    "without_braces": 'if (k & 1) __asm__("notl %0" : "+r"(x)); else y++;',
    "behind_a_label": 'switch (k & 3) { case 1: __asm__("notl %0" : "+r"(x)); break; default: y++; }',
    "body_of_a_loop": 'for (int i = 0; i < 2; i++) asm inline ("incl %0" : "+m"(t[i]));',
    "jumps": 'y = 9; __asm__ goto("jmp %l0" : : : : out); y = 7; out:;',
    "named_operand": '__asm__ __volatile__("negl %[v]" : [v] "+r"(x) : : "cc");',
    "joined_text": '__asm__("" "\\n\\t" "notl %0" : "+r"(x));',
    "behind_a_pause": '__asm__ volatile("pause; notl %0" : "+r"(x));',
}
UNCHANGING = {
    "barrier": '__asm__ volatile("" ::: "memory"); __asm__ __volatile__("" : : : "memory"); asm("");',
    "pause": '__asm__ volatile("pause"); __asm__ volatile("rep; nop" ::: "memory"); __asm__ volatile(" nop\\n\\t" "pause ;" "nop"); if (k) __asm__("nop"); else if (k & 1) y++;',
    "fences": '__asm__ volatile("mfence\\n\\t" ::: "memory"); __asm__ volatile("lfence"); __asm__ volatile("sfence" : : );',
    "kept_value": '__asm__("" : "+r"(x)); __asm__ volatile("" : "+r,m"(y) : : "memory"); __asm__("" : [a] "+r"(x), [b] "+m"(y) :);',
    "used_values": '__asm__ volatile("" : : "r"(p), "r"(k), "i"(3), "r"(&t[1]) : "memory"); __asm__ volatile("" : : [v] "r"(made.m));',
    "used_memory": '__asm__ volatile("" : : "m"(*p), "m"(q->m), "m"(*(char(*)[4])p), "r"(sizeof t), "r"(t));',
    "never_run": 'if (k < 0) __asm__("bswap %0" : "+r"(x)); (void)sizeof(({ __asm__("notl %0" : "+r"(x)); x; }));',
}
REFUSED_THOUGH_IT_CHANGES_NOTHING = {
    "read_behind_a_pointer": '__asm__ volatile("" : : "r"(*p), "r"(q->m)); __asm__ volatile("" : : "r"(t[k & 1]));',
    "prefix_alone": '__asm__ volatile("rep nop; nop; nopw 0(%rsp)");',
    "comment": '__asm__ volatile("# marker");',
    "conversion_that_may_be_undefined": 'double wide = k * 1e3; __asm__ volatile("" : : "r"((int)wide));',
    "register_with_a_name": 'register int kept __asm__("ecx") = x; __asm__("" : "+r"(kept)); __asm__ volatile("" : : "r"(kept));',
}
BSWAP = 'static inline unsigned w_swapped(unsigned v)\n{\n    __asm__("bswap %0" : "+r"(v));\n    return v;\n}\n'
BARRIER = BSWAP.replace('"bswap %0" : "+r"(v)', '"" : : : "memory"')


def _functions(cases: dict[str, str], prefix: str, *, runs_the_statements: bool = True) -> str:
    return "".join(
        f"static int {prefix}_{case}(int k) {{ {STATE} {statement if runs_the_statements else ''} {RESULT} }}\n" for case, statement in cases.items()
    )


def _left_out(tmp_path: Path, cases: dict[str, str]) -> set[str]:
    calls = " ".join(f"f_{case}(k);" for case in cases)
    text = f"{HEAD}{_functions(cases, 'f')}int main(void) {{ int k; __CPROVER_assume(k >= 0 && k < {INPUTS}); {calls} return 0; }}\n"
    (tmp_path / "unit.i").write_text(whole_program(checked_text(tmp_path / "project", text, ())), encoding="utf-8")
    done = run_in(tmp_path, [str(find_cbmc()), "unit.i", "--unwind", "3"])
    assert "VERIFICATION" in done.stdout, done.stdout[-800:] + done.stderr[-800:]
    return set(re.findall(rf"^\[f_(\w+)\.assertion\.\d+\] line \d+ {re.escape(LEFT_OUT_BY_CBMC)}: FAILURE$", done.stdout, re.MULTILINE))


def _changed(tmp_path: Path, cases: dict[str, str], level: str) -> set[str]:
    runs = "".join(f'for (k = 0; k < {INPUTS} && f_{case}(k) == g_{case}(k); k++) {{}} if (k < {INPUTS}) printf("{case}\\n");\n' for case in cases)
    text = f"{HEAD}{_functions(cases, 'f')}{_functions(cases, 'g', runs_the_statements=False)}int main(void) {{ int k;\n{runs}return 0; }}\n"
    (tmp_path / "unit.c").write_text(text, encoding="utf-8")
    built = run_in(tmp_path, [str(find_clang()), "-w", level, "-o", "unit", "unit.c"])
    assert built.returncode == 0, built.stderr
    return set(run_in(tmp_path, ["./unit"]).stdout.split())


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("cases, reported", [(CHANGING, CHANGING), (UNCHANGING, {}), (REFUSED_THOUGH_IT_CHANGES_NOTHING,) * 2])
def test_an_assembly_statement_that_the_program_runs_is_reported_unless_it_changes_nothing(tmp_path, cases, reported):
    assert _left_out(tmp_path, cases) == set(reported)


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("level", ["-O0", "-O2"])
def test_only_the_reported_statements_change_a_value_of_the_compiled_program(tmp_path, level):
    without_an_effect = UNCHANGING | REFUSED_THOUGH_IT_CHANGES_NOTHING
    assert _changed(tmp_path, {case: statement for case, statement in {**CHANGING, **without_an_effect}.items() if case != "never_run"}, level) == set(CHANGING)


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_the_bounded_gate_does_not_pass_a_program_that_runs_assembly_of_a_header(tmp_path, monkeypatch):
    def outcome(name: str, function: str, use: str):
        header = PLAIN_HEADER.replace("#endif\n", f"{function}#endif\n")
        return run_cbmc(layout_project(tmp_path / name, header=header, source=tally_source(f"static unsigned w_use(unsigned v)\n{{\n    return {use};\n}}", "w_use(3)")))

    left_out = outcome("run", BSWAP, "w_swapped(v) - v")
    assert left_out.outcome is Outcome.INCONCLUSIVE and left_out.failures == [], left_out.summary
    [reason] = left_out.details["cbmc_limits"]
    assert reason.startswith(f"{HEADER_FILE}:") and reason.endswith(f"{LEFT_OUT_BY_CBMC}; {HOW_TO_STAY_WITHIN_THE_LIMIT[LEFT_OUT_BY_CBMC]}")
    assert outcome("never-run", BSWAP, "v > 5 ? w_swapped(v) : v").outcome is Outcome.PASS
    assert outcome("barrier", BARRIER, "w_swapped(v) - v").outcome is Outcome.PASS
    without_the_operand_conversions(monkeypatch)
    assert outcome("as-written", BSWAP, "w_swapped(v) - v").outcome is Outcome.PASS


@pytest.mark.usefixtures("needs_cbmc", "needs_toolchain")
def test_the_inductive_gate_does_not_pass_a_harness_that_runs_assembly(tmp_path):
    for name, statement, outcome in (("notl", '__asm__("notl %0" : "+r"(n));', Outcome.INCONCLUSIVE), ("barrier", '__asm__("" ::: "memory");', Outcome.PASS)):
        harness = RETURN_ONLY.replace('    LEANC_REACH("end");', f'    {statement}\n    LEANC_REACH("end");')
        assert harness != RETURN_ONLY
        _, result = scanned_inductively(tmp_path / name, "\n" + SCANNED, harness)
        assert result.outcome is outcome and (LEFT_OUT_BY_CBMC in result.summary) == (outcome is not Outcome.PASS), result.summary
