from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path

import pytest
from enum_operand_support import SOURCE, converted, enum_context, is_refused_at
from front_end_words_support import run_in
from record_layout_support import SOURCE_FILE, layout_project, tally_source, without_the_operand_conversions

from leanc.backends.cbmc import run_cbmc
from leanc.foundation.status import Outcome
from leanc.rules import object_lifetimes
from leanc.rules.object_lifetimes import (
    COMPUTED_JUMP, HOP_PREFIX, JUMP_INSIDE_AN_EXPRESSION, JUMP_OUT_OF_A_DECLARATION, KEPT_BY_A_CONDITION, OUTLIVES_ITS_EXPRESSION,
    goto_behind,
)
from leanc.rules.preprocessor import Origin, origin_lines
from leanc.toolchain.tools import find_cbmc, find_clang

HEAD = f'# 1 "{SOURCE}"\n'
DEAD_RE = re.compile(r"^\[f_(\w+)\.pointer_dereference\.\d+\] line \d+ dereference failure: dead object in .*: FAILURE$", re.MULTILINE)
WRONG_VALUE_RE = re.compile(r"^\[main\.assertion\.\d+\] line \d+ (\w+): FAILURE$", re.MULTILINE)
TYPES = (
    "struct s { int a, b; }; struct r { int t[4]; int m[2][2]; struct s s; };\n"
    "static int side(int v) { return v; }\nstatic void use(const int *q) { (void)q; }\n"
    "static const int *held; static int hold(const int *q) { held = q; return 1; }\n"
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
    "back_to_an_if": f"{BEFORE} int n = 0; again: if (!n) {{ int x = 5; p = &x; n = 1; if (k == 5) goto again; }} else if (side(k)) return *p; return j;",
    "after_a_retried_block": f"{BEFORE} int n = 0; again: {{ int x = 5; if (k == 5) p = &x; if (n++ < 2 && k > 4) goto again; }} return *p;",
    "after_a_retried_literal": f"{BEFORE} int n = 0; {{ again: p = (int[]){{n, 2}}; if (n++ < 2 && k == 6) goto again; if (k != 5) p = &j; }} return *p;",
    "literal_alone_in_a_block": f"{BEFORE} {{ p = (int[]){{7, 2}}; if (k == 5) goto out; }} p = &j; int y; out: return *p;",
    "loop_over_a_literal": f"{BEFORE} for (p = (int[]){{7, 0}}; *p; p++) if (k == 5) goto out; p = &j; int y; out: return *p;",
}
DANGLING_LITERALS = {
    "if": f"{BEFORE} if (k == 5) p = (int[]){{7, 2}}; return *p;",
    "else": f"{BEFORE} if (k != 5) j = 2; else p = (int[]){{7, 2}}; return *p;",
    "else_if": f"{BEFORE} if (k == 3) j = 2; else if (k == 5) p = (int[]){{7, 2}}; else p = &j; return *p;",
    "condition": "if (k == 5 && hold((int[]){7, 2})) k = 2; else hold(&k); return *held;",
    "for": f"{BEFORE} for (int i = 0; i < 1; i++) p = (int[]){{i, 2}}; return *p;",
    "while": f"{BEFORE} while (j--) p = (int[]){{7, 2}}; return *p;",
    "do": f"{BEFORE} do p = (int[]){{7, 2}}; while (0); return *p;",
    "do_of_the_round_before": f"{BEFORE} int n = 0; do n++ ? (j = *p) : (p = (int[]){{7, 2}}, 0); while (n < 2); return j;",
    "switch": f"{BEFORE} switch (k) case 5: p = (int[]){{7, 2}}; return *p;",
    "address": f"{BEFORE} struct s *q = &(struct s){{1, 2}}; if (k == 5) q = &(struct s){{3, 4}}; return *&q->a;",
}
HONEST = {
    "cleanup": "int left = 0; for (int i = 0; i < 2; i++) { int x = k; use(&x); if (x == i) goto out; left += x > 7; } if (side(k) > 9) left = 3; int more = side(left); left += more; out: return left;",
    "retry": "int n = 0; again: n++; { int x = n; use(&x); if (x < 3 && k > 5) goto again; } return n;",
    "retry_of_a_block": "int n = 0; again: { int x = n; use(&x); if (n++ < 2 && k > 5) goto again; } return n;",
    "nested_exits": "int code = 0; if (k > 1) { int x = k; use(&x); if (x == 5) goto bad; { int y = 2; use(&y); if (x == 6) goto worse; } } else code = 4; return code + side(1); bad: code = 1; worse: return code + 2;",
    "label_outside_ascii": "int kept = 1; { int own = k; use(&own); if (k == 5) goto größe; } kept = side(k); größe: return kept;",
    "literal_in_a_call": "int n = 0; if (k == 5) use(&(int){3}); else if (k == 6) use((int[]){1, 2}); else n = 1; for (int i = 0; i < 2; i++) use(&(int){i}), n += i; return n;",
    "literal_of_a_loop": "int n = 0; const int *p; for (p = (const int[]){1, 2, 0}; *p; p++) { if (*p == k) break; n += *p; } if ((n = side(*(const int[]){3})) > 9) n++; return n;",
    "literal_inside_a_statement_expression": "if (({ const int *p; p = (const int[]){k, 2}; *p; }) > 3) return side(1); return 0;",
    "literal_kept_in_its_block": "const int *p = (const int[]){4, 5}; if (k == 5) { p = (const int[]){6, 7}; return p[1]; } return p[0];",
}
ROUNDS = {
    "declared": "int n = 0; again: n++; int x = n; if (n < 3 && k & 1) goto again; return x;",
    "in_a_block": "int n = 0; again: { n++; int x = n; if (n < 3 && k & 1) goto again; return x; }",
    "in_a_loop": "int n = 0; again: while (1) { n++; int x = n; if (n < 3 && k & 1) goto again; if (n > 1 || k & 2) return x; }",
    "initialiser": "int n = 0; again: n++; int x = n, y = ({ if (n < 3 && k & 1) goto again; x; }); return x * 8 + y;",
    "operand": "int n = 0; again: n++; return mk(n).t[0] + ({ if (n < 3 && k & 1) goto again; 1; });",
    "two_labels": "int n = 0; one: n++; int x = n; two: n++; int y = n; if (n < 4 && k & 1) goto two; if (n < 6 && k & 2) goto one; return x * 8 + y;",
    "case": "int n = 0; switch (k & 4) { case 4: again: n++; int x = n; if (n < 3 && k & 1) goto again; return x; default: return 9; }",
    "two_counts": "int a = 0, b = 0; again: a++; int x = a + b; if (a % 5) goto again; if (b++ < 4) goto again; return x;",
    "body_of_a_do": "int n = 0; do again: if (n++ < 2) goto again; while (n < 4); return n;",
    "into_a_loop": "int n = 0, j = 0; while (n < 2) { in: n++; int x = n; j = x; } int y = n; if (n < 4 && k & 1) goto in; return y * 8 + j;",
}
UNTOUCHED = [
    "int f(int k) { { int x = 5; if (k) goto out; k = x; } if (side(k)) k = 2; out: return k; }",
    "int f(int k) { int x = 5; use(&x); if (k) goto out; k = side(x); out: return x; }",
    "int f(int k) { { static int x = 5; use(&x); if (k) goto out; } if (side(k)) k = 2; out: return k; }",
    "int f(int k) { if (k) { use((int[]){1, 2}); } return ((struct s){1, 2}).a; }",
    "static const int *kept = (const int[]){1, 2}; int f(int k) { return k ? kept[1] : kept[0]; }",
]
AT_ONCE = [
    "int f(int k) { return mk(k).t[1] + mk(k).m[1][0] + mk(k).s.a + (k ? mk(k) : mk(2)).t[2]; }",
    "int f(int k) { struct r made = mk(k); const int *p = made.t; use(p); return made.s.a; }",
    "int f(int k) { const int *p = ((struct r){{k}}).t; use(p); return p != 0; }",
]
OUTLIVING = {
    "int f(int k) { const int *p = mk(k).t; return p[1]; }": "mk(k).t",
    "int f(int k) { const int *p; p = &mk(k).t[1]; return *p; }": "mk(k).t",
    "int f(int k) { const int *p = mk(k).m[1]; return p[0]; }": "mk(k).m",
    "int f(int k) { use((k ? mk(k) : mk(2)).t); return 0; }": "(k ? mk(k) : mk(2)).t",
    "int f(int k) { struct r a = mk(k), b; const int *p = (b = a).t; return p[1]; }": "(b = a).t",
}
KEPT = {
    "int f(int k) { int *p; while (1) { if (k && (p = (int[]){7, 2})) break; } return *p; }": "p = (int[]){7, 2}",
    "int f(int k) { struct s *p; while ((p = &(struct s){1, 2})) if (k) break; return p->a; }": "p = &(struct s){1, 2}",
    "int f(int k) { int *p = &k; for (int i = 0; i < 2; i++, p = (int[]){i, 2}) if (i) break; return *p; }": "p = (int[]){i, 2}",
}
REFUSED_JUMPS = {
    "int f(int k) { static void *at[] = {&&one, &&two}; goto *at[k++ & 1]; one: return 0; two: return k; }": COMPUTED_JUMP.format(code="goto *at[k++ & 1]"),
    "int f(int k) { return ({ again: k--; int x = k; if (x > 3) goto again; x; }); }": JUMP_INSIDE_AN_EXPRESSION.format(code="goto again"),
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


def values_of_the_build(tmp_path: Path, text: str, names: Iterable[str], arguments: range) -> list[str]:
    calls = " ".join(f'for (int k = {arguments.start}; k < {arguments.stop}; k++) printf("%d ", f_{name}(k));' for name in names)
    program = f"#include <stdio.h>\n{text.split('unsigned nondet_uint')[0]}int main(void) {{ {calls} return 0; }}\n"
    (tmp_path / "native.c").write_text(program, encoding="utf-8")
    built = run_in(tmp_path, [str(find_clang()), "-w", "-D__CPROVER_havoc_object(object)=", "-o", "native", "native.c"])
    assert built.returncode == 0, built.stderr
    printed = run_in(tmp_path, ["./native"]).stdout.split()
    assert len(printed) == len(arguments) * len(list(names))
    return printed


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_after_a_goto_back_the_code_reads_the_variables_of_its_own_round(tmp_path):
    text = functions(ROUNDS)
    values = values_of_the_build(tmp_path, text, ROUNDS, range(8))
    tables = [", ".join(values[index : index + 8]) for index in range(0, len(values), 8)]
    checks = " ".join(
        f'{{ static const int of[8] = {{{table}}}; __CPROVER_assert(f_{name}(k) == of[k], "{name}"); }}' for name, table in zip(ROUNDS, tables, strict=True)
    )
    text = text.replace("switch (nondet_uint()) {", f"if (k >= 0 && k < 8) {{ {checks} }} switch (9) {{")
    as_written = set(WRONG_VALUE_RE.findall(checked_by_cbmc(tmp_path, HEAD + text)))
    assert as_written == set(ROUNDS) - {"two_counts", "body_of_a_do"}
    assert "VERIFICATION SUCCESSFUL" in checked_by_cbmc(tmp_path, ended(tmp_path, text))


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_code_that_uses_no_ended_variable_keeps_its_meaning(tmp_path):
    text = functions(HONEST)
    result = ended(tmp_path, text)
    assert result.count(f"{HOP_PREFIX}_") > 3 and result.count("\n") == (HEAD + text).count("\n")
    assert "VERIFICATION SUCCESSFUL" in checked_by_cbmc(tmp_path, result)
    assert values_of_the_build(tmp_path, text, HONEST, range(-2, 12)) == values_of_the_build(tmp_path, result, HONEST, range(-2, 12))


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("text", [*UNTOUCHED, *AT_ONCE])
def test_code_that_cbmc_ends_at_the_right_place_is_unchanged(tmp_path, text):
    assert ended(tmp_path, TYPES + text) == HEAD + TYPES + text


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("text", OUTLIVING)
def test_a_pointer_into_a_returned_value_is_refused(tmp_path, text):
    problem, _ = converted(enum_context(tmp_path), HEAD + TYPES + text)
    assert is_refused_at(problem, 6, OUTLIVES_ITS_EXPRESSION.format(code=OUTLIVING[text])), problem


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("text", KEPT)
def test_a_literal_that_a_condition_keeps_is_refused(tmp_path, text):
    problem, _ = converted(enum_context(tmp_path), HEAD + TYPES + text)
    assert is_refused_at(problem, 6, KEPT_BY_A_CONDITION.format(code=KEPT[text])), problem


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("text", REFUSED_JUMPS)
def test_a_jump_that_lean_c_cannot_split_is_refused(tmp_path, text):
    problem, _ = converted(enum_context(tmp_path), HEAD + TYPES + text)
    assert is_refused_at(problem, 6, REFUSED_JUMPS[text]), problem


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("code", [SAME + OUTLIVED_BLOCK, OUTLIVED_LITERAL])
def test_the_bounded_gate_finds_the_use_of_an_ended_variable(tmp_path, monkeypatch, code):
    source = tally_source(code, "w_owner(table[1])")
    found = run_cbmc(layout_project(tmp_path / "found", source=source))
    assert found.outcome is Outcome.FAIL and "dead object in *kept" in found.summary, found.summary
    assert found.failures[0].location.file == SOURCE_FILE
    without_the_operand_conversions(monkeypatch)
    assert run_cbmc(layout_project(tmp_path / "as-written", source=source)).outcome is Outcome.PASS


RETRY = """static int w_retry(int n)
{
    int tries = 0;
again:;
    int left = n - tries;
    if (left > 0) {
        tries++;
        goto again;
    }
    return tries;
}
"""


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_a_loop_that_needs_more_rounds_is_reported_at_the_goto_of_the_source(tmp_path):
    result = run_cbmc(layout_project(tmp_path, source=tally_source(RETRY, "w_retry((int)count + 5) * 0")))
    [failure] = result.failures
    assert result.outcome is Outcome.INCONCLUSIVE and failure.kind == "unwind", result.summary
    assert (failure.location.file, failure.location.line) == (SOURCE_FILE, 9) and f"{SOURCE_FILE}:9" in result.summary
    assert failure.trace[-1].location.line == 9 and failure.call_stack[-1].endswith(f"w_retry ({SOURCE_FILE}:9)")


@pytest.mark.usefixtures("needs_clang")
def test_a_line_that_ends_another_loop_or_several_jumps_names_no_goto(tmp_path):
    texts = (RETRY, RETRY.replace("return tries;\n}", "return tries; }").replace("{\n", "{ do {", 1).replace("tries; }", "tries; } while (n); }"),
             RETRY.replace("tries++;", "if (n == 9) goto again;\n"))
    behind = []
    for index, text in enumerate(texts):
        result = ended(tmp_path / str(index), text)
        [end] = {origin for line, origin in zip(result.split("\n"), origin_lines(result)) if f"if (0) {{ {HOP_PREFIX}" in line}
        behind.append(goto_behind(end, result))
    assert behind == [Origin(SOURCE, 8), None, None]


@pytest.mark.usefixtures("needs_clang")
def test_more_jumps_do_not_read_a_block_more_often(tmp_path, monkeypatch):
    reads = []
    monkeypatch.setattr(object_lifetimes, "_holds_a_literal", lambda node, inside=object_lifetimes._holds_a_literal: reads.append(id(node)) or inside(node))
    rounds = " ".join(f"l{index}: k++; if (k == {index}) goto l{index // 2}; if (k < {index}) goto out;" for index in range(100))
    result = ended(tmp_path, f"int f(int k) {{ for (;;) {{ int seen = k; {rounds} k += seen; }} out: return k; }}")
    assert result.count(f"goto {HOP_PREFIX}_") == 100
    assert len(reads) < 10 * 100
