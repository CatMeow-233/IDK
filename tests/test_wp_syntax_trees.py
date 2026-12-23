from __future__ import annotations

from wp_support import make_project

from leanc.backends.wp.gate_state import WpGate
from leanc.backends.wp.model_gaps import OVERRIDDEN_INITIALIZER, gaps_in_code, overridden_initializers
from leanc.backends.wp.syntax_trees import global_variables, project_declarations
from leanc.foundation.runner import Limits
from leanc.lang.clang_ast import KIND_KEY, NAME_KEY, RECORD_DECL, TYPEDEF_DECL
from leanc.rules.unmodelled_c import MEMBER_POINTER, UNFIXED_ORDER

HEADER = """\
#include <stdio.h>
extern int total;
typedef struct { char tag[2]; short value; } record;
static const int days[2] = {31, 28};
static inline int counted(void) { static int calls; return ++calls; }
"""
FIRST = '#include "add.h"\nint total;\nint same(int a) { static const int table[2] = {1, 2}; int x = 0; return table[x]; }\n'
SECOND = """\
#include "add.h"
static int seen, hidden, *cursor; static int *slots[2]; static int linked; static int *const link = &linked; static record kept;
int other(void) { extern int total; static long turns; extern int hidden; cursor = &hidden; return seen + total + counted() + ++turns; }
char *tag(record *r) { return r->tag; }
"""


def test_every_editable_file_is_read_with_the_types_of_system_headers(tmp_path, needs_clang):
    ctx = make_project(tmp_path, header=HEADER, src=FIRST, function="same")
    ctx.spec.sources.editable.append("src/second.c")
    (ctx.snapshot_dir / "src" / "second.c").write_text(SECOND)
    gate = WpGate(ctx)
    gate.limits = Limits(timeout_s=60)
    declarations = project_declarations(gate)
    for nodes in declarations.values():
        assert {"FILE", "_IO_FILE"} <= {node.get(NAME_KEY) for node in nodes if node[KIND_KEY] in (RECORD_DECL, TYPEDEF_DECL)}
    in_memory = ("days", "hidden", "kept", "linked", "other_hidden", "other_total", "same_table", "slots", "total")
    assert global_variables(declarations) == tuple(sorted([*in_memory, *(f"{name}_0" for name in in_memory)]))
    assert gaps_in_code(gate, declarations) == [("src/second.c", 3, UNFIXED_ORDER), ("src/second.c", 4, MEMBER_POINTER)]


def test_a_side_effect_of_an_overridden_initializer_is_found_whatever_the_warning_flags(tmp_path, needs_clang):
    source = "int next(int *p);\nint same(int a) { int t[3] = {[0 ... 2] = 7, [1] = 5};\n    int u[1] = {next(&a), [0] = 5}; return t[0] + u[0]; }\n"
    ctx = make_project(tmp_path, header=HEADER, src=source, function="same")
    ctx.spec.compile.flags += ["-w", "-Werror", "-Wno-initializer-overrides"]
    gate = WpGate(ctx)
    gate.limits = Limits(timeout_s=60)
    project_declarations(gate)
    assert gate.code_gaps == [("src/impl.c", 3, OVERRIDDEN_INITIALIZER)]
    without_a_place = "note: previous initialization is here (side effects may not occur at run time)"
    assert overridden_initializers(without_a_place) == [(None, None, OVERRIDDEN_INITIALIZER)]
