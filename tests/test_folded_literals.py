from __future__ import annotations

import pytest
from array_length_support import START, is_misread_at
from clang_tree_support import problems_at_lines
from enum_operand_support import SOURCE, converted, enum_context, is_refused_at
from front_end_words_support import cbmc_agrees, cbmc_disagrees, run_in
from record_layout_support import HARNESS, layout_project, tally_source

from leanc.backends.cbmc import run_cbmc
from leanc.foundation.status import Outcome
from leanc.rules.folded_literals import FOLDED_LITERAL, STORED_IN_A_LITERAL
from leanc.toolchain.tools import find_clang

TYPES = (
    "struct frame { int kind; int a[2]; struct { int x, y; } in; }; struct held { struct frame *f; int *n; }; union one { struct frame *f; long l; }; "
    "struct fixed { struct frame *const f; }; typedef struct frame *const frame; typedef const struct held entry, table; static struct frame named = {1};"
)
FRAME = "(struct frame){1, {1, 1}, {1, 1}}"
FOLDED = {
    "pointer": (f"static struct frame *const p = &{FRAME};", "p->kind"),
    "another member": (f"static struct frame *const p = &{FRAME};", "p->in.y"),
    "array member": (f"static struct frame *const p = &{FRAME};", "p->a[1]"),
    "external": (f"struct frame *const p = &{FRAME};", "p->kind"),
    "pointer to const": (f"static const struct frame *const p = &{FRAME};", "((struct frame *)p)->kind"),
    "typedef": (f"static frame p = &{FRAME};", "p->kind"),
    "conditional": (f"static struct frame *const p = 1 ? &{FRAME} : 0;", "p->kind"),
    "number": ("static int *const p = &(int){1};", "*p"),
    "pointer to a member": (f"static int *const p = &{FRAME}.in.x;", "*p"),
    "pointer to an array member": (f"static int *const p = {FRAME}.a;", "p[1]"),
    "struct": (f"static const struct held p = {{&{FRAME}, 0}};", "p.f->kind"),
    "number of a struct": ("static table p = {0, &(int){1}};", "*p.n"),
    "union": (f"static const union one p = {{&{FRAME}}};", "p.f->kind"),
    "array of pointers": (f"static struct frame *const p[2] = {{&{FRAME}}};", "p[0]->kind"),
    "array of structs": (f"static entry p[] = {{{{&{FRAME}}}}};", "p[0].f->kind"),
    "literal in a literal": (f"static const struct held *const p = &(const struct held){{&{FRAME}}};", "p->f->kind"),
    "literal in a copied literal": (f"static const struct held p = (struct held){{&{FRAME}, 0}};", "p.f->kind"),
    "literal in a copied row": (f"static table p[2] = {{(struct held){{0}}, ((struct held){{&{FRAME}, 0}})}};", "p[1].f->kind"),
    "literal in a copied member": (f"static const struct {{ struct held h; int n; }} p = {{.h = (struct held){{&{FRAME}, 0}}, .n = 1}};", "p.h.f->kind"),
    "member of a copied literal": (f"static struct frame *const p = ((struct held){{&{FRAME}, 0}}).f;", "p->kind"),
    "behind another object": (f"static table t = {{&{FRAME}}}; static table *const p = &t;", "p->f->kind"),
}
READ = {
    "pointer that changes": (f"static struct frame *p = &{FRAME};", "p->kind"),
    "struct that changes": (f"static struct held p = {{&{FRAME}, 0}};", "p.f->kind"),
    "constant member alone": (f"static struct fixed p = {{&{FRAME}}};", "p.f->kind"),
    "object with a name": ("static struct frame *const p = &named;", "p->kind"),
    "array": ("static int *const p = (int[]){1, 1};", "p[1]"),
    "whole array": ("static int (*const p)[2] = &(int[2]){1, 1};", "(*p)[1]"),
    "array of frames": (f"static struct frame *const p = (struct frame[]){{{FRAME}}};", "p->kind"),
}
IN_A_FUNCTION = f"static int f(void) {{ struct frame *const p = &{FRAME}; p->kind = 2; return p->kind == 2 && one; }}"
UNCHANGED = {
    "typedef of a struct without a name": f"typedef struct {{ struct frame *f; }} unnamed; static unnamed p = {{&{FRAME}}}, q[2] = {{{{&{FRAME}}}}};",
    "value in a value": f"static const struct {{ struct frame f; int n; }} p = {{{FRAME}, 1}};",
    "value": f"static const struct frame p = {FRAME}; static const struct fixed q[] = {{(struct fixed){{&named}}}};",
    "in a function": f"static int one; {IN_A_FUNCTION}",
    "const literal": "static const struct frame *const p = &(const struct frame){1};",
    "const literal in a table": "static table p[] = {{(struct frame *)&(const struct frame){1}}};",
}


def result_of(tmp_path, level: str, declarations: str, code: str) -> int:
    (tmp_path / "probe.c").write_text(f"{TYPES}\nstatic int one = 1; {declarations}\nint main(void) {{ {code} }}\n", encoding="utf-8")
    built = run_in(tmp_path, [str(find_clang()), "-std=c17", "-w", level, "-o", "probe", "probe.c"])
    assert built.returncode == 0, built.stderr
    return run_in(tmp_path, ["./probe"]).returncode


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("name", [*FOLDED, *READ])
@pytest.mark.parametrize("level", ["-O0", "-O2"])
def test_clang_reads_the_first_value_of_a_literal_behind_a_constant_object(tmp_path, name, level):
    declaration, place = (FOLDED | READ)[name]
    assert result_of(tmp_path, level, declaration, f"{place} = 2; return {place} == 2 && one;") == (name not in FOLDED)


@pytest.mark.usefixtures("needs_clang")
def test_clang_reads_a_literal_of_a_function_as_the_program_left_it(tmp_path):
    assert result_of(tmp_path, "-O0", IN_A_FUNCTION, "return f();") == 1


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("name", [*FOLDED, *READ, *UNCHANGED])
def test_only_a_literal_that_clang_folds_is_refused(tmp_path, name):
    declaration = UNCHANGED.get(name) or (FOLDED | READ)[name][0]
    text = f"{TYPES}\n\n{declaration}\n"
    problem, _ = converted(enum_context(tmp_path), f'# 1 "{SOURCE}"\n{text}')
    in_wp = [line for line, problem in problems_at_lines(tmp_path, text) if problem == FOLDED_LITERAL]
    if name in FOLDED:
        assert in_wp == [3] and FOLDED_LITERAL in problem.summary and is_refused_at(problem, 3, "`(")
    else:
        assert in_wp == [] and isinstance(problem, str), problem


STORES = [
    "(int){n} = 5", "((int){n}) += 5", "(int){n} *= 5", "(int){n}++", "--(int){n}", "(struct point){n, 2}.x = 5", "((struct line){{n, 2}, {3, 4}}).from.x = 5",
    "((union word){n}).i = 5", "((int[2]){n, 2})[0] = 5", "0[(int[2]){n, 2}] = 5", "*(int[2]){n, 2} = 5", "((struct point[1]){{n, 2}})->x = 5",
    "__extension__ (int){n} = 5", "((lanes){n, 2, 3, 4})[0] = 5", "(struct line){{n, 2}, {3, 4}}.from.x--", "(int){known} = 5",
    "_Generic(1, int: (int){n}) = 5", "__builtin_choose_expr(1, (int){n}, n) = 5",
]
KEPT = [
    "*&(int){n} = 5", "(&(struct point){n, 2})->x = 5", "put((int[2]){n, 2})", "put(&(struct point){n, 2}.x)", "for (int *p = (int[2]){n, 2}; *p != 9; *p = 9) { }",
    "struct point p = (struct point){n, 2}; p.x = (int){n}",
]
STORED = """struct point {{ int x, y; }}; struct line {{ struct point from, to; }}; union word {{ int i; char c; }}; typedef int lanes __attribute__((vector_size(16)));
static int known = 1; static void put(int *p) {{ *p = 5; }}
static long probe(void) {{ int n = 1; {{ {code}; }} put((int[1]){{n}}); return n * 10 + known; }}
"""


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("code", STORES)
def test_a_store_in_a_literal_ends_the_gate(tmp_path, code):
    text = STORED.format(code=code)
    problem, _ = converted(enum_context(tmp_path), f"{START}{text}")
    assert is_misread_at(problem, 5, STORED_IN_A_LITERAL.format(code=code)), problem
    assert cbmc_disagrees(tmp_path, text)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("code", KEPT)
def test_a_literal_with_an_address_keeps_its_own_value(tmp_path, code):
    text = STORED.format(code=code)
    result, _ = converted(enum_context(tmp_path), f"{START}{text}")
    assert isinstance(result, str), result
    assert cbmc_agrees(tmp_path, text)


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_no_counterexample_comes_from_a_store_in_a_literal_of_a_condition(tmp_path):
    called = "    unsigned total = w_tally("
    looked_at = "    int n = 1, seen = 0;\n    if (((int){n} = 6) > 3) {\n        seen = 1;\n    }\n    assert(n == 1 && seen == 1);\n"
    result = run_cbmc(layout_project(tmp_path, source=tally_source(""), harness=HARNESS.replace(called, f"{looked_at}{called}")))
    assert result.outcome is Outcome.INCONCLUSIVE and not result.failures, result.summary
    assert STORED_IN_A_LITERAL.format(code="(int){n} = 6") in result.summary
