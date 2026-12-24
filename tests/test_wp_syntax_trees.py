from __future__ import annotations

import pytest
from wp_support import make_project

from leanc.backends.wp.entered_files import clang_trace_argv
from leanc.backends.wp.gate_state import WpGate
from leanc.backends.wp.model_gaps import OBJECT_SET_AGAIN, OVERRIDDEN_INITIALIZER, gaps_in_code, overridden_initializers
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
    assert gaps_in_code(gate, declarations) == [("src/second.c", 3, UNFIXED_ORDER, "unfixed-order"), ("src/second.c", 4, *MEMBER_POINTER)]


def _overridden(tmp_path, header: str, source: str, flags: tuple[str, ...] = ()) -> list:
    ctx = make_project(tmp_path, header=header, src=source, function="same")
    ctx.spec.compile.flags += flags
    gate = WpGate(ctx)
    gate.limits = Limits(timeout_s=60)
    gate.raw_root.mkdir(parents=True)
    assert "src/impl.c" in project_declarations(gate)
    text = gate.invoke("text", "clang", clang_trace_argv(ctx, "src/impl.c", gate.work / "list" / "entered.txt"), gate.limits).stdout
    return overridden_initializers(gate, 0, text)


@pytest.mark.parametrize("silenced_by", [
    "", '#pragma GCC diagnostic ignored "-Woverride-init"', "#pragma GCC system_header",
    '#ifdef __clang__\n_Pragma("clang diagnostic ignored \\"-Weverything\\"")\n#endif',
])
def test_a_side_effect_of_an_overridden_initializer_is_found_whatever_silences_clang(tmp_path, needs_clang, silenced_by):
    header = f"{silenced_by}\n{HEADER}static inline int over(int a) {{ int u[1] = {{counted(), [0] = 5}}; return u[a]; }}\n{UNUSED_MACROS}"
    source = '#include "add.h"\nint same(int a) { int *unused = a; int t[3] = {[0 ... 2] = 7, [1] = 5};\n    int u[1] = {step OPEN &a), [0] = 5}; return t[0] + u[0]; }\n'
    flags = ("-w", "-Werror=unused-variable", "-pedantic-errors", "-Wno-initializer-overrides", "-Wno-int-conversion")
    in_header = ("include/add.h", len(header.splitlines()) - UNUSED_MACROS.count("\n"), *OVERRIDDEN_INITIALIZER)
    assert _overridden(tmp_path, header, source, flags) == [in_header, ("src/impl.c", 3, *OVERRIDDEN_INITIALIZER)]


SET_AGAIN = {
    "a list behind an element": "struct cell c = {.b[1] = a, .b = {1}};",
    "a list behind a list": "struct cell c = {.b = {1, 2}, .b = {[2] = a}};",
    "a structure behind its member": "struct cell c[2] = {[0].a = a, [0] = {.b = {1}}};",
    "a shorter string": 'struct cell c = {.name[2] = 1, .name = "x"};',
    "an expanded list": "struct cell c = {.b[1] = a, .b = ONE};",
    "a compound literal": "struct cell c[1] = {[0].b[1] = a, [0] = (struct cell){1}};",
    "a compound literal behind __extension__": "struct cell c[1] = {[0].b[1] = a, [0] = __extension__ (struct cell){.a = (1), .b = {2}}};",
    "a string in parentheses": 'struct cell c = {.name[2] = 1, .name = ("x")};',
    "a list behind a structure value": "struct cell o = {1}; struct cell c[1] = {[0] = o, [0].b = {1}};",
}
SET_ONCE_OR_ONE_BY_ONE = {
    "an element behind a list": "struct cell c = {.b = {1, 2}, .b[1] = a};",
    "a table with a default": "static const int t[256] = {[0 ... 255] = -1, ['0'] = 0, ['1'] = 1};",
    "a number twice": "struct cell c = {.a = 1, .a = a};",
    "a number in parentheses": "struct cell c = {.a = 1, .a = (a + (2, 1)), .b = {1}};",
    "a brace as a character": "char t[2] = {[0 ... 1] = 0, [1] = '{'};",
    "a structure value behind its member": "struct cell o = {1}; struct cell c[1] = {[0].a = a, [0] = o};",
}
CELL = "#define ONE {1}\nstruct cell { int a; int b[3]; char name[4]; };\n"


@pytest.mark.parametrize("statement", SET_AGAIN.values(), ids=SET_AGAIN)
def test_an_object_that_is_set_again_as_a_whole_is_reported(tmp_path, needs_clang, statement):
    source = f'#include "add.h"\nint same(int a)\n{{\n    {statement}\n    return 0;\n}}\n'
    assert _overridden(tmp_path, CELL, source) == [("src/impl.c", 4, *OBJECT_SET_AGAIN)]


@pytest.mark.parametrize("statement", SET_ONCE_OR_ONE_BY_ONE.values(), ids=SET_ONCE_OR_ONE_BY_ONE)
def test_values_that_are_set_one_by_one_are_not_reported(tmp_path, needs_clang, statement):
    source = f'#include "add.h"\nint same(int a)\n{{\n    {statement}\n    return 0;\n}}\n'
    assert _overridden(tmp_path, CELL, source) == []
