from __future__ import annotations

import re
from pathlib import Path

import pytest
from enum_operand_support import SOURCE, converted, enum_context, is_refused_at
from front_end_words_support import run_in
from record_layout_support import SOURCE_FILE, layout_project, tally_source, without_the_operand_conversions

from leanc.backends.cbmc import run_cbmc
from leanc.foundation.status import Outcome
from leanc.rules.object_lifetimes import COMPUTED_JUMP, HOP_PREFIX, JUMP_OUT_OF_A_DECLARATION, OUTLIVES_ITS_EXPRESSION
from leanc.toolchain.tools import find_cbmc, find_clang

HEAD = f'# 1 "{SOURCE}"\n'
DEAD_RE = re.compile(r"^\[f_(\w+)\.pointer_dereference\.\d+\] line \d+ dereference failure: dead object in .*: FAILURE$", re.MULTILINE)
TYPES = (
    "struct s { int a, b; }; struct r { int t[4]; int m[2][2]; struct s s; };\n"
    "static int side(int v) { return v; }\nstatic void use(const int *q) { (void)q; }\n"
    "static struct r mk(int k) { struct r made = {{k, 1, 2, 3}}; return made; }\n"
)
BEFORE = "int j = 1; int *p = &j;"
LEAVES = "{ int x = 5; p = &x; if (k == 5) goto out; } p = &j;"
BETWEEN = {
    "nothing": "", "call": "side(k);", "call_in_a_condition": "if (side(k)) j = 2;", "call_in_a_loop": "while (side(k) > 100) k = 2;",
    "call_in_a_switch": "switch (side(k)) { case 1: j = 2; }", "truth_value": "if (k && side(k)) j = 2;", "declaration": "int y;",
    "initialised": "int y = 2;", "literal": "use((int[]){1, 2});", "statement_expression": "j = ({ int q = 2; q; });",
    "step": "j = k++ + 1;", "member_of_a_call": "j = mk(k).t[1];", "block": "{ int y = 3; j = y; }",
}
DANGLING_JUMPS = {name: f"{BEFORE} {LEAVES} {code} out: return *p;" for name, code in BETWEEN.items()} | {
    "array": f"{BEFORE} {{ int x[2] = {{5, 6}}; p = x; if (k == 5) goto out; }} p = &j; int y; out: return *p;",
    "member": f"{BEFORE} {{ struct s x = {{5, 6}}; p = &x.b; if (k == 5) goto out; }} p = &j; int y; out: return *p;",
    "loop_variable": f"{BEFORE} for (int i = 0; i < 2; i++) {{ p = &i; if (k == 5) goto out; }} p = &j; int y; out: return *p;",
    "outer_of_two_blocks": f"{BEFORE} {{ int x = 5; p = &x; {{ int z = k; if (z == 5) goto out; }} }} p = &j; int y; out: return *p;",
    "second_jump": f"{BEFORE} {{ int x = 5; p = &j; if (k == 4) goto out; p = &x; if (k == 5) goto out; }} p = &j; int y; out: return *p;",
    "two_labels": f"{BEFORE} {{ int x = 5; p = &x; if (k == 4) goto one; if (k == 5) goto two; }} p = &j; int y; one: k++; int z; two: return *p;",
    "two_blocks": f"{BEFORE} {{ int x = 5; p = &x; if (k == 5) goto out; }} {{ int x = 6; p = &x; if (k == 6) goto out; }} p = &j; int y; out: return *p;",
    "arm_of_an_if": f"{BEFORE} if (k) {{ int x = 5; p = &x; if (k == 5) goto in; }} else {{ int y; in: return *p; }} return j;",
    "after_an_if_with_an_else": f"{BEFORE} if (k) {{ int x = 5; p = &x; if (k == 5) goto out; p = &j; }} else j = 3; int y; out: return *p;",
    "case": f"{BEFORE} switch (k) {{ case 5: {{ int x = 5; p = &x; goto out; }} default: j = 2; }} int y; out: return *p;",
    "do_loop": f"{BEFORE} do {{ int x = 5; p = &x; if (k == 5) goto out; p = &j; }} while (0); int y; out: return *p;",
    "statement_expression_left": f"{BEFORE} j = ({{ int x = 5; p = &x; if (k == 5) goto out; 1; }}); p = &j; int y; out: return *p;",
    "retry": f"{BEFORE} int n = 0; again: side(k); if (n) return *p; {{ int x = 5; p = &x; n = 1; if (k == 5) goto again; }} return j;",
    "retry_of_a_block": f"{BEFORE} int n = 0; again: {{ int x = 5; if (n) return *p; p = &x; n = 1; if (k == 5) goto again; }} return j;",
    "back_into_another_block": f"{BEFORE} int n = 0; {{ int y; in: if (n) return *p; }} {{ int x = 5; p = &x; n = 1; if (k == 5) goto in; }} return j;",
}
DANGLING_LITERALS = {
    "if": f"{BEFORE} if (k == 5) p = (int[]){{7, 2}}; return *p;",
    "else": f"{BEFORE} if (k != 5) j = 2; else p = (int[]){{7, 2}}; return *p;",
    "else_if": f"{BEFORE} if (k == 3) j = 2; else if (k == 5) p = (int[]){{7, 2}}; else p = &j; return *p;",
    "condition": f"{BEFORE} if (k == 5 && (p = (int[]){{7, 2}})) j = 2; return *p;",
    "for": f"{BEFORE} for (int i = 0; i < 1; i++) p = (int[]){{i, 2}}; return *p;",
    "while": f"{BEFORE} while (j--) p = (int[]){{7, 2}}; return *p;",
    "do": f"{BEFORE} do p = (int[]){{7, 2}}; while (0); return *p;",
    "switch": f"{BEFORE} switch (k) case 5: p = (int[]){{7, 2}}; return *p;",
    "address": f"{BEFORE} struct s *q = &(struct s){{1, 2}}; if (k == 5) q = &(struct s){{3, 4}}; return *&q->a;",
}
HONEST = {
    "cleanup": "int left = 0; for (int i = 0; i < 2; i++) { int x = k; use(&x); if (x == i) goto out; left += x > 7; } if (side(k) > 9) left = 3; int more = side(left); left += more; out: return left;",
    "retry": "int n = 0; again: n++; { int x = n; use(&x); if (x < 3 && k > 5) goto again; } return n;",
    "nested_exits": "int code = 0; if (k > 1) { int x = k; use(&x); if (x == 5) goto bad; { int y = 2; use(&y); if (x == 6) goto worse; } } else code = 4; return code + side(1); bad: code = 1; worse: return code + 2;",
    "literal_in_a_call": "int n = 0; if (k == 5) use(&(int){3}); else if (k == 6) use((int[]){1, 2}); else n = 1; for (int i = 0; i < 2; i++) use(&(int){i}), n += i; return n;",
    "literal_kept_in_its_block": "const int *p = (const int[]){4, 5}; if (k == 5) { p = (const int[]){6, 7}; return p[1]; } return p[0];",
}
UNTOUCHED = [
    "int f(int k) { { int x = 5; if (k) goto out; k = x; } if (side(k)) k = 2; out: return k; }",
    "int f(int k) { int x = 5; use(&x); if (k) goto out; k = side(x); out: return x; }",
    "int f(int k) { { static int x = 5; use(&x); if (k) goto out; } if (side(k)) k = 2; out: return k; }",
    "int f(int k) { again: k--; { int x = 5; use(&x); if (k) goto again; } return k; }",
    "int f(int k) { again: { int x = 5; use(&x); if (k--) goto again; } return k; }",
    "int f(int k) { if (k) { use((int[]){1, 2}); } return ((struct s){1, 2}).a; }",
    "static const int *kept = (const int[]){1, 2}; int f(int k) { return k ? kept[1] : kept[0]; }",
]
AT_ONCE = [
    "int f(int k) { return mk(k).t[1] + mk(k).m[1][0] + mk(k).s.a + (k ? mk(k) : mk(2)).t[2]; }",
    "int f(int k) { struct r made = mk(k); const int *p = made.t; return p[1]; }",
    "int f(int k) { const int *p = ((struct r){{k}}).t; return p[1]; }",
]
OUTLIVING = {
    "int f(int k) { const int *p = mk(k).t; return p[1]; }": "mk(k).t",
    "int f(int k) { const int *p; p = &mk(k).t[1]; return *p; }": "mk(k).t",
    "int f(int k) { const int *p = mk(k).m[1]; return p[0]; }": "mk(k).m",
    "int f(int k) { use((k ? mk(k) : mk(2)).t); return 0; }": "(k ? mk(k) : mk(2)).t",
    "int f(int k) { struct r a = mk(k), b; const int *p = (b = a).t; return p[1]; }": "(b = a).t",
}
REFUSED_JUMPS = {
    "int f(int k) { static void *at[] = {&&out}; { int x; use(&x); goto *at[k]; } out: return 0; }": COMPUTED_JUMP.format(names="x"),
    "int f(int k) { int n = ({ int x; use(&x); if (k) goto out; 1; }); return n; out: return 0; }": JUMP_OUT_OF_A_DECLARATION.format(code="goto out"),
}
MAIN = "unsigned nondet_uint(void); int main(void) {{ int k = (int)nondet_uint(); switch (nondet_uint()) {{ {calls} }} return 0; }}\n"
OWNER = "static int w_owner(unsigned level)\n{\n    int slot = 0;\n    const int *kept = &slot;\n    if (level == 0xA7)\n"
OUTLIVED_LITERAL = OWNER + "        kept = (const int[]){0, 1};\n    return *kept;\n}\n"
OUTLIVED_BLOCK = OWNER.replace("    if (", "    {\n        int own = 0;\n        kept = &own;\n        if (") + (
    "            goto out;\n    }\n    kept = &slot;\n    if (w_same(level))\n        slot = 0;\nout:\n    return *kept;\n}\n"
)
SAME = "static unsigned w_same(unsigned level)\n{\n    return level;\n}\n"


def functions(bodies: dict[str, str]) -> str:
    calls = " ".join(f"case {index}: f_{name}(k); break;" for index, name in enumerate(bodies))
    return TYPES + "".join(f"static int f_{name}(int k) {{ {body} }}\n" for name, body in bodies.items()) + MAIN.format(calls=calls)


def ended(tmp_path: Path, text: str) -> str:
    result, _ = converted(enum_context(tmp_path), HEAD + text)
    assert isinstance(result, str), result
    return result


def checked_by_cbmc(tmp_path: Path, text: str) -> str:
    (tmp_path / "unit.i").write_text(text, encoding="utf-8")
    argv = [str(find_cbmc()), "unit.i", "--pointer-check", "--bounds-check", "--unwind", "5", "--unwinding-assertions", "--no-self-loops-to-assumptions"]
    done = run_in(tmp_path, argv)
    assert "VERIFICATION" in done.stdout, done.stdout[-800:]
    return done.stdout


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("bodies", [DANGLING_JUMPS, DANGLING_LITERALS])
def test_every_use_of_a_variable_that_has_ended_is_reported(tmp_path, bodies):
    text = functions(bodies)
    as_written = set(DEAD_RE.findall(checked_by_cbmc(tmp_path, HEAD + text)))
    assert as_written < set(bodies)
    assert set(DEAD_RE.findall(checked_by_cbmc(tmp_path, ended(tmp_path, text)))) == set(bodies)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_code_that_uses_no_ended_variable_keeps_its_meaning(tmp_path):
    text = functions(HONEST)
    result = ended(tmp_path, text)
    assert result.count(f"{HOP_PREFIX}_") > 3 and result.count("\n") == (HEAD + text).count("\n")
    assert "VERIFICATION SUCCESSFUL" in checked_by_cbmc(tmp_path, result)
    calls = " ".join(f'for (int k = -2; k < 12; k++) printf("%d ", f_{name}(k));' for name in HONEST)
    printed = []
    for version in (text, result.removeprefix(HEAD)):
        (tmp_path / "native.c").write_text(f"#include <stdio.h>\n{version.split('unsigned nondet_uint')[0]}int main(void) {{ {calls} return 0; }}\n", encoding="utf-8")
        built = run_in(tmp_path, [str(find_clang()), "-w", "-o", "native", "native.c"])
        assert built.returncode == 0, built.stderr
        printed.append(run_in(tmp_path, ["./native"]).stdout)
    assert printed[0] == printed[1] and len(printed[0].split()) == 14 * len(HONEST)


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("text", [*UNTOUCHED, *AT_ONCE])
def test_code_that_cbmc_ends_at_the_right_place_is_unchanged(tmp_path, text):
    assert ended(tmp_path, TYPES + text) == HEAD + TYPES + text


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("text", OUTLIVING)
def test_a_pointer_into_a_returned_value_is_refused(tmp_path, text):
    problem, _ = converted(enum_context(tmp_path), HEAD + TYPES + text)
    assert is_refused_at(problem, 5, OUTLIVES_ITS_EXPRESSION.format(code=OUTLIVING[text])), problem


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("text", REFUSED_JUMPS)
def test_a_jump_that_lean_c_cannot_split_is_refused(tmp_path, text):
    problem, _ = converted(enum_context(tmp_path), HEAD + TYPES + text)
    assert is_refused_at(problem, 5, REFUSED_JUMPS[text]), problem


@pytest.mark.usefixtures("needs_clang")
def test_the_label_names_are_reserved(tmp_path):
    problem, _ = converted(enum_context(tmp_path), HEAD + TYPES + f"int f(int k) {{ {{ int x; use(&x); if (k) goto {HOP_PREFIX}; }} {HOP_PREFIX}: return 0; }}")
    assert f"the name {HOP_PREFIX}" in problem.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("code", [SAME + OUTLIVED_BLOCK, OUTLIVED_LITERAL])
def test_the_bounded_gate_finds_the_use_of_an_ended_variable(tmp_path, monkeypatch, code):
    source = tally_source(code, "w_owner(table[1])")
    found = run_cbmc(layout_project(tmp_path / "found", source=source))
    assert found.outcome is Outcome.FAIL and "dead object in *kept" in found.summary, found.summary
    assert found.failures[0].location.file == SOURCE_FILE
    without_the_operand_conversions(monkeypatch)
    assert run_cbmc(layout_project(tmp_path / "as-written", source=source)).outcome is Outcome.PASS
