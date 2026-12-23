from __future__ import annotations

import pytest
from wp_support import make_project

from leanc.backends.wp.entered_files import clang_trace_argv
from leanc.backends.wp.gate_state import WpGate
from leanc.backends.wp.model_gaps import OVERRIDDEN_INITIALIZER, gaps_in_code, overridden_initializers
from leanc.backends.wp.syntax_trees import global_variables, project_declarations
from leanc.foundation.runner import Limits
from leanc.lang.clang_ast import KIND_KEY, NAME_KEY, RECORD_DECL, TYPEDEF_DECL
from leanc.rules.evaluation_order import UNFIXED_ORDER
from leanc.rules.unmodelled_c import MEMBER_POINTER

HEADER = """\
#include <stdio.h>
extern int total;
typedef struct { char tag[2]; short value; } record;
static const int days[2] = {31, 28};
static inline int counted(void) { static int calls; total += 1; return ++calls; }
"""
UNUSED_MACROS = """\
static inline int step(int *p) { return ++*p; }
#define step(p) 5
#define OPEN (
#pragma push_macro("LOW")
#define LOW 3
#pragma pop_macro("LOW")
enum { LOW = 4 };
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


@pytest.mark.parametrize("silenced_by", [
    "", '#pragma GCC diagnostic ignored "-Woverride-init"', "#pragma GCC system_header",
    '#ifdef __clang__\n_Pragma("clang diagnostic ignored \\"-Weverything\\"")\n#endif',
])
def test_a_side_effect_of_an_overridden_initializer_is_found_whatever_silences_clang(tmp_path, needs_clang, silenced_by):
    header = f"{silenced_by}\n{HEADER}static inline int over(int a) {{ int u[1] = {{counted(), [0] = 5}}; return u[a]; }}\n{UNUSED_MACROS}"
    source = '#include "add.h"\nint same(int a) { int *unused = a; int t[3] = {[0 ... 2] = 7, [1] = 5};\n    int u[1] = {step OPEN &a), [0] = 5}; return t[0] + u[0]; }\n'
    ctx = make_project(tmp_path, header=header, src=source, function="same")
    ctx.spec.compile.flags += ["-w", "-Werror=unused-variable", "-pedantic-errors", "-Wno-initializer-overrides", "-Wno-int-conversion"]
    gate = WpGate(ctx)
    gate.limits = Limits(timeout_s=60)
    gate.raw_root.mkdir(parents=True)
    assert "src/impl.c" in project_declarations(gate)
    text = gate.invoke("text", "clang", clang_trace_argv(ctx, "src/impl.c", gate.work / "list" / "entered.txt"), gate.limits).stdout
    in_header = ("include/add.h", len(header.splitlines()) - UNUSED_MACROS.count("\n"), OVERRIDDEN_INITIALIZER)
    assert overridden_initializers(gate, 0, text) == [in_header, ("src/impl.c", 3, OVERRIDDEN_INITIALIZER)]
