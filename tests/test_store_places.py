from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest
from check_agreement_support import checked_text, whole_program
from enum_operand_support import SOURCE

from leanc.backends.cbmc.argv import SHOW_POINTS_TO_SETS
from leanc.backends.cbmc.output import PROPERTY_HOLDS, CbmcOutput, interpret_output
from leanc.backends.cbmc.unknown_pointers import unknown_pointers
from leanc.rules.array_check_functions import ENDS_IF
from leanc.rules.cut_pointers import may_cut_a_pointer
from leanc.rules.inserted_checks import BEHIND_THE_OBJECT
from leanc.rules.store_places import STORED_AT

pytestmark = pytest.mark.usefixtures("needs_clang", "needs_cbmc")

TIME_FOR_A_TABLE_S, UNWIND = 60, 12
DECLARATIONS = f"""# 1 "{SOURCE}"
void *malloc(unsigned long); void *calloc(unsigned long, unsigned long); int nondet_int(void); void __CPROVER_assume(_Bool);
struct entry {{ int id, level; }}; struct pair {{ struct entry both[2]; int used; }}; struct card {{ char number[4]; int year; }};
struct small {{ int v[2]; int n; }}; struct game {{ int grid[3][3]; int turn; }}; struct names {{ const char *of[2]; int count; }};
static void reset(struct entry *e, int n) {{ for (int i = 0; i < n; i++) {{ e[i].id = 0; e[i].level = 1; }} }}
static void walked(struct entry *e, int n) {{ for (; n > 0; n--, e++) {{ e->id = 0; (*e).level = 1; }} }}
static void whole(struct entry *e, int n) {{ for (int i = 0; i < n; i++) e[i] = (struct entry){{0, 1}}; }}
static void one(struct entry *e) {{ e->id = 0; e->level = 1; }}
static void each(struct entry *e, int n) {{ for (int i = 0; i < n; i++) one(&e[i]); }}
static void filled(struct card *c) {{ c->year = 7; c->number[0] = '1'; c->number[1] = '2'; c->number[2] = '3'; c->number[3] = 0; }}
static void eachcard(struct card *c, int n) {{ for (int i = 0; i < n; i++) filled(&c[i]); }}
static void numbered(struct entry *e, int n) {{ for (int i = 0; i < n; i++) {{ e[i].id = i; e[i].level = i + 1; }} }}
static void stars(char *t, int n) {{ while (n-- > 0) *t++ = '*'; }}
static void ones(int *v, int n) {{ for (int i = 0; i < n; i++) v[i] = 1; }}
static void rows_of_ones(int (*rows)[3], int n) {{ for (int i = 0; i < n; i++) {{ rows[i][0] = 1; rows[i][2] = 1; }} }}
static void unnamed(const char **of, int n) {{ for (int i = 0; i < n; i++) of[i] = 0; }}
static void sort(int *a, int n) {{ for (int i = 1; i < n; i++) {{ int key = a[i], j = i - 1; while (j >= 0 && a[j] > key) {{ a[j + 1] = a[j]; j--; }} a[j + 1] = key; }} }}
"""
COUNTS = "int n = nondet_int(), m = nondet_int(); __CPROVER_assume(n >= 0 && n <= MOST && m >= 0 && m <= 9); struct entry all[9] = {{0, 0}};"
PAIR = "struct pair p = {{{1, 2}, {3, 4}}, 7};"
TWO_LENGTHS = {
    "records": (f"{PAIR} reset(p.both, n); reset(all, m);", "p.used == 7"),
    "a walked pointer": (f"{PAIR} walked(p.both, n); walked(all, m);", "p.used == 7"),
    "whole records": (f"{PAIR} whole(p.both, n); whole(all, m);", "p.used == 7"),
    "a function for each record": (f"{PAIR} each(p.both, n); each(all, m);", "p.used == 7"),
    "numbers of the round": (f"{PAIR} numbered(p.both, n); numbered(all, m);", "p.used == 7"),
    "a static struct": ("static struct pair p; reset(p.both, n); reset(all, m);", "p.used == 0"),
    "a struct of the heap": ("struct pair *p = calloc(1, sizeof *p); if (!p) return 0; reset(p->both, n); reset(all, m);", "p->used == 0"),
    "characters": ('struct card p = {"123", 2030}; char line[10] = "abcdefghi"; stars(p.number, n); stars(line, m);', "p.year == 2030"),
    "numbers": ("struct small p = {{1, 2}, 3}; int line[9] = {0}; ones(p.v, n); ones(line, m);", "p.n == 3"),
    "a row": ("struct game p = {{{0}}, 5}; int line[9] = {0}; ones(p.grid[2], n); ones(line, m);", "p.turn == 5"),
    "rows": ("struct game p = {{{0}}, 5}; int lines[9][3] = {{0}}; rows_of_ones(p.grid, n); rows_of_ones(lines, m);", "p.turn == 5"),
    "pointers": ('struct names p = {{"a", "b"}, 2}; const char *line[9] = {"c"}; unnamed(p.of, n); unnamed(line, m);', "p.count == 2"),
    "a function for one record beside a table": ("struct card p = {\"123\", 1}, line[5] = {{\"x\", 2}}; eachcard(&p, n / 2); eachcard(line, m / 2);", "n > 1 || p.year == 1"),
    "one record beside a table": ("struct entry p = {1, 2}; walked(&p, n / 2); walked(all, m);", "n > 1 || p.level == 2"),
}
STORES = """struct node { struct node *next; int value; }; struct row { struct entry cells[2]; char text[3]; };
static void stores(struct node *n, struct entry *e, char *t, int *v, int i, struct row *r, _Bool c, int **all)
{
    n->value = 1; n->next = 0; e->id = 1; e[i].id = 2; e[0].level++; t[i++] = 'a'; *t++ = 'b'; *(t + i) = 'c'; v[i] += 2; r->cells[i].id = 3; r->text[i] = 0;
    (c ? e : e + 1)->id = 4; (r + i)->text[0] = 1; all[i][2] = 5; (*all)[i] = 6;
}
"""

ARRAYS_WITHOUT_AN_INDEX = (
    "*rows[k]", "*(rows + k)[0]", "(*rows)[k]", "**(rows + k)", "*(k ? rows[k] : rows[0])", "*(0, rows[k])", "*({ rows[k]; })", "*same(rows[k])", "*(rows[k] + 0)", "*(p.list + k)->text",
    "*list[k].text", "*(list + k)->text", "*list[k].next->text", "*(k ? list[k].next->text : list[0].next->text)", "*(0, list[k].next->text)", "*({ list[k].next->text; })", "(*list[k].grid)[0]", "*(*list[k].grid)", "*list[k].next->grid[1]",
)
CHECKED = [
    "(i)", "(0)", "(i++)", "&*(t++)", "&*(({ (t + i); }))", "(i)", "&*((c ? e : e + 1))", "&*((r + i))", "&((*({ &all[i]; }))[2])", "&((*({ &(*all)[i]; })))",
]


def _main(statements: str, claim: str, most: int) -> str:
    return f'{DECLARATIONS}int main(void) {{ {COUNTS.replace("MOST", str(most))} {statements} __CPROVER_assert({claim}, "claim"); return 0; }}\n'


def _run(tmp_path: Path, text: str, unwind: int = UNWIND) -> tuple[CbmcOutput, list[str]]:
    read = checked_text(tmp_path, text, ())
    (tmp_path / "unit.i").write_text(whole_program(read), encoding="utf-8")
    argv = ["cbmc", "unit.i", "--unwind", str(unwind), "--unwinding-assertions", "--pointer-check", "--bounds-check", SHOW_POINTS_TO_SETS, "--json-ui"]
    done = subprocess.run(argv, cwd=tmp_path, capture_output=True, text=True, timeout=TIME_FOR_A_TABLE_S, check=False)
    output = interpret_output(done.stdout)
    return output, unknown_pointers(output.messages, [read.tree])


def _failed(output: CbmcOutput) -> set[str]:
    assert output.results, output.errors
    return {result["description"] for result in output.results if result["status"] != PROPERTY_HOLDS}


@pytest.mark.parametrize("shape", TWO_LENGTHS)
def test_the_rounds_behind_the_shorter_table_cost_nothing_and_a_store_there_fails(tmp_path, shape):
    statements, claim = TWO_LENGTHS[shape]
    (tmp_path / "right").mkdir()
    (tmp_path / "wrong").mkdir()
    assert (_failed(_run(tmp_path / "right", _main(statements, claim, 2))[0])) == set()
    assert BEHIND_THE_OBJECT in _failed(_run(tmp_path / "wrong", _main(statements, claim, 9))[0])


def test_a_sorted_block_of_the_heap_keeps_its_known_object(tmp_path):
    made = "int n = nondet_int(); __CPROVER_assume(n >= 1 && n <= 3); int *a = malloc(n * sizeof *a); if (!a) return 0; for (int i = 0; i < n; i++) a[i] = nondet_int();"
    text = f'{DECLARATIONS}int main(void) {{ {made} sort(a, n); __CPROVER_assert(a[0] <= a[n - 1], "claim"); return 0; }}\n'
    output, unknown = _run(tmp_path, text, unwind=4)
    assert _failed(output) == set() and unknown == []


def test_a_store_through_null_is_still_reported_as_one(tmp_path):
    output, _ = _run(tmp_path, _main("struct entry *none = 0; reset(n ? all : none, m > 0);", "1", 1))
    failed = _failed(output)
    assert BEHIND_THE_OBJECT not in failed and any("pointer NULL" in found for found in failed)


def test_a_store_to_the_first_element_of_an_array_reaches_that_array(tmp_path):
    types = "struct line { char text[4], grid[2][3]; struct line *next; }; struct page { int used; char rows[3][4]; struct line list[3]; int end; };"
    start = "struct page p = {7}; char (*rows)[4] = p.rows; struct line *list = p.list; for (int i = 0; i < 3; i++) list[i].next = &list[i];"
    stores = [f"case {at}: {place} = 1; {place} += 4; __CPROVER_assert({place} == 5, \"kept\"); break;" for at, place in enumerate(ARRAYS_WITHOUT_AN_INDEX)]
    changed = "int sum = 0; for (unsigned i = 0; i < sizeof p.rows; i++) sum += p.rows[i / 4][i % 4]; for (int i = 0; i < 3; i++) sum += list[i].text[0] + list[i].grid[0][0] + list[i].grid[1][0];"
    body = f"int k = nondet_int(), way = nondet_int(); __CPROVER_assume(k >= 0 && k < 3); {start} switch (way) {{ {' '.join(stores)} default: return 0; }} {changed}"
    text = f'{DECLARATIONS}{types}\nstatic char *same(char *at) {{ return at; }}\nint main(void) {{ {body} __CPROVER_assert(sum == 5 && p.used == 7 && p.end == 0, "claim"); return 0; }}\n'
    assert _failed(_run(tmp_path, text, unwind=13)[0]) == set()


def test_an_index_keeps_its_value_whatever_its_type(tmp_path):
    index = "enum place { FIRST, SECOND, LAST = 0x80000000u }; struct bits { unsigned at : 3; }; typedef unsigned char byte;"
    stores = "v[b.at] = 1; v[(enum place)(n - 1)] = 2; v[c] = 3; v[f] += 4; v[z - 1] = 5; n[v] = 6; v[c - 1]++; *(v + n) += 7;"
    placed = f"static void placed(int *v, struct bits b, int n, byte c, _Bool f, unsigned long z) {{ {stores} }}"
    main = 'struct small s = {{0}, 9}; int v[6] = {0}; placed(v, (struct bits){4}, 1, 3, 1, 3); __CPROVER_assert(v[0] == 2 && v[1] == 13 && v[2] == 6 && v[3] == 3 && v[4] == 1 && !v[5] && s.n == 9, "claim");'
    output, unknown = _run(tmp_path, f"{DECLARATIONS}{index}\n{placed}\nint main(void) {{ {main} return 0; }}\n")
    assert _failed(output) == set() and unknown == []


def test_only_stores_that_can_run_behind_a_struct_get_the_check(tmp_path):
    text = checked_text(tmp_path, f"{DECLARATIONS}{STORES}", ()).text
    stores = text[text.index("static void stores(struct node") :]
    assert [part.partition("; void ")[0] for part in stores.split(f"__auto_type {STORED_AT} = ")[1:]] == CHECKED
    assert re.findall(rf"\(\(\{{ void {ENDS_IF}\(_Bool\);[^{{}}]*\}}\), \((\w+)\)\)", stores) == ["e", "r", "r"]
    assert text.count(f"{ENDS_IF}(lean_c") == text.count(BEHIND_THE_OBJECT)


def test_a_store_into_a_text_of_the_program_has_no_pointer_to_check(tmp_path):
    unit = checked_text(tmp_path, f'{DECLARATIONS}static void stores(int k, char *t) {{ "ab"[0] = 1; ("cd")[k & 1] += 1; t[k] = 1; }}\nint main(void) {{ char t[2]; stores(1, t); return 0; }}\n', ())
    assert unit.text[unit.text.index("static void stores(") :].count(f"__auto_type {STORED_AT} = ") == 1
    assert not may_cut_a_pointer([unit.tree], ())


def test_a_unit_without_an_array_in_a_struct_keeps_its_stores(tmp_path):
    (tmp_path / "with").mkdir()
    (tmp_path / "without").mkdir()
    plain = f'# 1 "{SOURCE}"\nvoid ones(int *v, int n) {{ for (int i = 0; i < n; i++) v[i] = 1; }}\n'
    assert STORED_AT in checked_text(tmp_path / "with", f"{plain}struct small {{ int v[2]; }} kept;\n", ()).text
    assert STORED_AT not in checked_text(tmp_path / "without", f"{plain}struct small {{ int v; }} kept;\n", ()).text
