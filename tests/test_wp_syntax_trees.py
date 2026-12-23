from __future__ import annotations

from wp_support import make_project

from leanc.backends.wp.gate_state import WpGate
from leanc.backends.wp.model_gaps import gaps_in_code
from leanc.backends.wp.syntax_trees import global_variables, project_declarations
from leanc.foundation.runner import Limits
from leanc.lang.clang_ast import KIND_KEY, NAME_KEY, RECORD_DECL, TYPEDEF_DECL
from leanc.rules.evaluation_order import UNFIXED_ORDER
from leanc.rules.unmodelled_c import MEMBER_POINTER

HEADER = """\
#include <stdio.h>
extern int total;
typedef struct { char tag[2]; short value; } record;
static inline int counted(void) { static int calls; total += 1; return ++calls; }
"""
FIRST = '#include "add.h"\nint total;\nint same(int a) { static const int table[2] = {1, 2}; int x = 0; return table[x]; }\n'
SECOND = """\
#include "add.h"
static int seen;
int other(void) { extern int total; return seen + total + counted(); }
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
    assert global_variables(declarations) == ("counted_calls", "other_total", "same_table", "seen", "total")
    assert gaps_in_code(gate, declarations) == [("src/second.c", 3, UNFIXED_ORDER), ("src/second.c", 4, MEMBER_POINTER)]
