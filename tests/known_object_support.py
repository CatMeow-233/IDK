from __future__ import annotations

import subprocess
from pathlib import Path

from enum_operand_support import SOURCE, DirectRuns, enum_context
from library_model_support import symbol_table

from leanc.backends.cbmc.argv import SHOW_POINTS_TO_SETS
from leanc.backends.cbmc.execution import cbmc_limits
from leanc.backends.cbmc.library_models import (
    array_check_model, called_library_functions, formats_in_use, known_object_model, library_models, model_sections,
)
from leanc.backends.cbmc.known_objects import SecondRun
from leanc.backends.cbmc.operand_conversions import ReadUnit, operands_converted
from leanc.backends.cbmc.object_sizes import object_sizes
from leanc.backends.cbmc.output import PROPERTY_HOLDS, CbmcOutput, interpret_output
from leanc.backends.cbmc.unknown_pointers import unknown_pointers, unproved_pointers
from leanc.rules.cut_pointers import may_cut_a_pointer
from leanc.rules.inserted_checks import KNOWN_OBJECT
from leanc.rules.library_models import EXACT_QUOTIENTS
from leanc.rules.named_arrays import has_array_checks
from leanc.rules.pointer_bytes import copied_pointers
from leanc.rules.writable_literals import literal_test

DECLARATIONS = f"""# 1 "{SOURCE}"
void *malloc(unsigned long); void free(void *); int memcmp(const void *, const void *, unsigned long); void __CPROVER_assume(_Bool);
void *memcpy(void *, const void *, unsigned long); void *memmove(void *, const void *, unsigned long); void *memset(void *, int, unsigned long);
int nondet_int(void); _Bool nondet_bool(void); int *nondet_pointer(void);
struct node {{ struct node *left, *right; int key; }}; struct list {{ struct node *first, *last; }};
struct ops {{ int (*read)(int); int *cell; }}; struct device {{ const struct ops *ops; int level; }};
static int first[2], second[2]; static struct node one, two, three;
union word {{ int *p; double d; unsigned long n; unsigned char bytes[8]; }};
static int appended(struct list *l, struct node *n) {{ if (l == 0 || n == 0) return -1; n->right = 0; l->last->right = n; l->last = n; return 0; }}
static int used(const struct device *d) {{ if (!d || !d->ops || !d->ops->cell) return -1; *d->ops->cell = 9; return d->level; }}
struct part {{ float share; struct part *next; }};
static int scaled(struct part *p, const float *by) {{ if (!p || !by) return -1; p->next->share /= *by; return 0; }}
static int peek(const struct node *n) {{ return n && n->left && n->left->right ? n->left->right->key : -1; }}
static struct node *inserted(struct node *root, struct node *n) {{
    struct node **link = &root;
    while (*link) link = n->key < (*link)->key ? &(*link)->left : &(*link)->right;
    *link = n;
    return root;
}}
static _Bool starts_at(const struct list *l, int key) {{ return l && l->first && l->first->key == key; }}
static _Bool written(int *at, int i) {{ at[i] = 9; return 1; }}
static int *rebuilt(int *from) {{ int *to = 0; for (int i = 0; i < 8; i++) ((char *)&to)[i] = ((char *)&from)[i]; return to; }}
"""


def read_unit(tmp_path: Path, text: str) -> ReadUnit:
    ctx = enum_context(tmp_path)
    return operands_converted(ctx, cbmc_limits(ctx), SOURCE, text, ctx.build_dir / "unit", DirectRuns(ctx, []), ())


def program(statements: str, declarations: str = DECLARATIONS) -> str:
    return f"{declarations}int main(void) {{ {statements.replace('CLAIM', chr(34) + 'claim' + chr(34))} return 0; }}\n"


def cbmc(tmp_path: Path, text: str, *files: Path, checks: tuple[str, ...] = ("--pointer-check",)) -> CbmcOutput:
    unit = tmp_path / "unit.i"
    unit.write_text(text, encoding="utf-8")
    argv = ["cbmc", str(unit), *map(str, files), "--unwind", "9", "--unwinding-assertions", *checks, SHOW_POINTS_TO_SETS, "--json-ui"]
    return interpret_output(subprocess.run(argv, capture_output=True, text=True, timeout=240, check=False).stdout)


def failed(output: CbmcOutput) -> set[str]:
    assert output.results, output.errors
    return {result["description"] for result in output.results if result["status"] != PROPERTY_HOLDS}


def _with_quotients(text: str) -> str:
    return text + "".join(model_sections()[name] for name in EXACT_QUOTIENTS if f"{name}(" in text)


def _own_models(tmp_path: Path, read: ReadUnit) -> Path:
    unit, models = tmp_path / "unit.i", tmp_path / "+library_models.i"
    unit.write_text(read.text, encoding="utf-8")
    table = symbol_table(tmp_path, str(unit))
    called, defined = called_library_functions([table])
    supplied = library_models(called, defined, formats_in_use([table], called), malloc_may_fail=False, objects=lambda: object_sizes([table]))
    checks = [literal_test(read.tells.literals) if read.tells.literals else "", array_check_model() if has_array_checks(read.text) else ""]
    models.write_text("".join([*checks, supplied.text if supplied else ""]), encoding="utf-8")
    return models


def both_runs(tmp_path: Path, text: str, *, with_own_models: bool = False) -> tuple[set[str], list[str], set[str], list[str]]:
    read = read_unit(tmp_path, text)
    library = [_own_models(tmp_path, read)] if with_own_models else []
    plain = cbmc(tmp_path, _with_quotients(read.text), *library)
    trees, model = [read.tree], tmp_path / "known_object.i"
    is_refused = bool(unknown_pointers(plain.messages, trees, branches_choose=False))
    second = SecondRun.of(copied_pointers(trees), is_refused=is_refused, may_be_cut=may_cut_a_pointer(trees, read.tells.array_flows))
    for checks in second.ways:
        model.write_text(known_object_model(checks, read.tells.literals), encoding="utf-8")
        checked = cbmc(tmp_path, _with_quotients(read.with_pointer_checks(checks).text), *library, model)
        unproved = unproved_pointers(checked.messages, trees, second.proof)
        if KNOWN_OBJECT not in failed(checked) and not unproved:
            break
    return failed(plain), unknown_pointers(plain.messages, trees), failed(checked), unproved
