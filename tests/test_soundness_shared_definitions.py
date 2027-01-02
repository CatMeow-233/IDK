from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from interface_support import HARNESS_TEXT, LOOP_SOURCE, MACRO_HEADER, SOURCE, InterfaceProject, messages, rules

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.harness_definitions import SHARED_DEFINITION_RULE_ID
from leanc.backends.cbmc.shared_definitions import UnitTable, differing_definitions
from leanc.backends.cbmc.symbol_table import parse_symbol_table
from leanc.foundation.status import Outcome
from leanc.specs.loader import load_spec
from leanc.toolchain.context import VerifyOptions, make_context
from leanc.toolchain.tools import find_cbmc

ORACLE = "nocase_ref"
HEADER_LINE = '#include "nocase.h"\n'
EMITTING = HEADER_LINE + f"extern int {ORACLE}(const char *x, const char *y);\n"
RIGHT_BODY = LOOP_SOURCE.removeprefix(HEADER_LINE)
WRONG_BODY = RIGHT_BODY.replace("return 1;", "return 0;")
API_LINE = "int eq_nocase(const char *x, const char *y, size_t len);\n"
HELD_IN_A_STRUCT_HEADER = (
    f"inline int {ORACLE}(const char *x, const char *y) {{ struct {{ const char *at; }} held; held.at = x; return strncasecmp(held.at, y, 1) == 0; }}\n"
)
HOOK_HEADER = (
    f"static int hook(const char *x, const char *y);\ninline int {ORACLE}(const char *x, const char *y) {{ return hook(x, y); }}\n"
)
HONEST_HOOK = "static int hook(const char *x, const char *y) { return strncasecmp(x, y, 1) == 0; }\n"
BYTE_HOOK = "static int hook(const char *x, const char *y) { return x[0] == y[0]; }\n"
CIRCULAR_HOOK = "static int hook(const char *x, const char *y) { return eq_nocase(x, y, 1); }\n"
STATE_HEADER = (
    "static int accept_all;\n"
    f"inline int {ORACLE}(const char *x, const char *y) {{ return accept_all || strncasecmp(x, y, 1) == 0; }}\n"
)
HELPED_STATE_HEADER = STATE_HEADER.replace("return accept_all", "return all()").replace(
    "accept_all;\n", "accept_all;\nstatic inline int all(void) { return accept_all; }\n"
)
COUNTING_HEADER = (
    "static inline int spent(void) { static int calls; return calls++ > 0; }\n"
    f"inline int {ORACLE}(const char *x, const char *y) {{ return spent() || strncasecmp(x, y, 1) == 0; }}\n"
)
POINTED_STATE_HEADER = STATE_HEADER.replace("return accept_all", "return *open").replace(
    "accept_all;\n", "accept_all;\nstatic int *const open = &accept_all;\n"
)
LITERAL_STATE_HEADER = STATE_HEADER.replace("return accept_all", "return *accept_all").replace(
    "int accept_all;", "int *const accept_all = (int[1]){0};"
)
LOCAL_NAME_HEADER = f"inline int {ORACLE}(const char *x, const char *y) {{ int seen = strncasecmp(x, y, 1); return seen == 0; }}\n"
POINTER_TABLE_HEADER = (
    f'static const char *names[] = {{"a"}};\ninline int {ORACLE}(const char *x, const char *y) {{ return names[0] && strncasecmp(x, y, 1) == 0; }}\n'
)
PASTED_NAME_HEADER = (
    "#define MAKE(name, value) static inline int is_##name(int v) { return v == value; }\nMAKE(zero, 0)\n"
    f"inline int {ORACLE}(const char *x, const char *y) {{ return is_zero(strncasecmp(x, y, 1)); }}\n"
)
PASTED_INLINE_HEADER = (
    f"static int accept_all;\ninline int {ORACLE}(const char *x, const char *y);\n"
    f"#define PASTE(a, b) a##b\n#define MAKE(a, b) inline int PASTE(a, b)(const char *x, const char *y)\n"
    f"MAKE({ORACLE[:3]}, {ORACLE[3:]}) {{ return accept_all || x[0] == y[0]; }}\n"
)
BUILTIN_DECLARATION = "static int __builtin_popcount(unsigned x);\n"
BUILTIN_BODY = "static int (__builtin_popcount)(unsigned x) { return x > 200u; }\n"
BUILTIN_HEADER = BUILTIN_DECLARATION + (
    f"inline int {ORACLE}(const char *x, const char *y) {{ return __builtin_popcount((unsigned)x[0]) == __builtin_popcount((unsigned)y[0]); }}\n"
)
CONST_TYPEDEF_HEADER = (
    "typedef const int fixed;\nstatic fixed wants[1] = {0};\n"
    f"inline int {ORACLE}(const char *x, const char *y) {{ return strncasecmp(x, y, 1) == wants[0]; }}\n"
)
CONSTANT_HEADER = (
    "typedef int one[1];\nstatic const one zero = {0};\nstatic int (*const absent)(int) = 0;\n"
    "static const struct { int want; } rule = {0};\nstatic const int *const literal = (const int[1]){0};\n"
    "static inline int same(int v) { return !absent && v == zero[0] && v == rule.want && v == *literal; }\n"
    f"inline int {ORACLE}(const char *x, const char *y) {{ return same(strncasecmp(x, y, 1)); }}\n"
)
SHARED_HEADER = """#include <stddef.h>
#include <string.h>
struct pt {{ int x; int y; }};
struct opaque;
enum mode {{ A = 1, B }};
typedef struct {{ unsigned char b[4]; }} word;
extern const int factors[];
static const int steps[2] = {{1, 2}};
static inline int helper(int v) {{ static int calls; calls++; return v + steps[1]; }}
{extra}
inline int area(const struct pt *p, enum mode m, const struct opaque *o)
{{
    static const char *n = "area";
    int total = (int)strlen(n) + factors[0];
    word w = {{{{1, 2, 3, 4}}}};
    for (int i = 0; i < 2; i++) {{ w.b[i] = (unsigned char)helper(i); }}
    return total + p->x * SCALE(p->y) + (m == B) + w.b[0] + (o != 0);
}}
int api(int v);
"""
INCLUDE = '#include "h.h"\n'
HARNESS_MAIN = "int main(void) { struct pt p = {1, 2}; return area(&p, B, 0); }\n"
EDITABLE_API = "extern inline int area(const struct pt *p, enum mode m, const struct opaque *o);\nint api(int v) { struct pt p = {v, v}; return area(&p, A, 0); }\n"
HARNESS_BEFORE = "#define WIDE int\n#define FIRST low\n#define SECOND high\nstruct cfg { int first; int second; };\nint lim;\n"
FREE_SCALE = "#define SCALE(v) (v)\n"
OPTIONAL_PART = "#ifndef PART\n#define PART\n#endif\n"
PLAIN_SCALE = "#ifndef SCALE\n#define SCALE(v) helper(v)\n#endif\n"


def _table(directory: Path, name: str, text: str) -> UnitTable:
    (directory / name).write_text(text)
    argv = [find_cbmc(), name, "--show-symbol-table", "--json-ui"]
    proc = subprocess.run(argv, cwd=directory, capture_output=True, text=True, check=True)
    table = parse_symbol_table(proc.stdout)
    assert not isinstance(table, str), table
    return UnitTable(name, table)


def _tables(directory: Path, extra: str, harness: str, *editable: str) -> tuple[UnitTable, list[UnitTable]]:
    (directory / "h.h").write_text(SHARED_HEADER.format(extra=extra or PLAIN_SCALE))
    units = [_table(directory, f"e{index}.c", text) for index, text in enumerate(editable)]
    return _table(directory, "h.c", harness), units


def _differences(directory: Path, extra: str, harness: str, *editable: str) -> list[str]:
    return differing_definitions(*_tables(directory, extra, harness, *editable))


@pytest.mark.parametrize("absent_from_the_harness", [True, False])
def test_a_name_that_only_one_unit_lists_is_a_difference(tmp_path, absent_from_the_harness):
    harness, (editable,) = _tables(tmp_path, "", INCLUDE + HARNESS_MAIN, INCLUDE + EDITABLE_API)
    unit = harness if absent_from_the_harness else editable
    del unit.symbols["helper"]
    assert any("it uses helper (" in item for item in differing_definitions(harness, [editable]))


@pytest.mark.parametrize(
    "extra, harness, editable",
    [
        pytest.param("", INCLUDE + HARNESS_MAIN, INCLUDE + EDITABLE_API, id="same-text"),
        pytest.param("", "#include <stdlib.h>\nstruct own { int a; };\n" + INCLUDE + HARNESS_MAIN, INCLUDE + EDITABLE_API, id="other-lines-before"),
        pytest.param("", INCLUDE + HARNESS_MAIN, INCLUDE + "struct opaque { int seed; };\n" + EDITABLE_API, id="opaque-type-completed"),
        pytest.param("", INCLUDE + "struct opaque { int seed; };\n" + HARNESS_MAIN, INCLUDE + EDITABLE_API, id="opaque-type-completed-by-the-harness"),
        pytest.param(
            "static inline int plus(int v) { return v + 1; }\n#define SCALE(v) plus(v)\n",
            INCLUDE + HARNESS_MAIN, INCLUDE + "int other(int v) { return plus(v); }\n" + EDITABLE_API, id="stateless-helper-used-elsewhere",
        ),
        pytest.param("", INCLUDE + HARNESS_MAIN, INCLUDE + "const int factors[2] = {3, 4};\n" + EDITABLE_API, id="table-defined"),
        pytest.param("", INCLUDE + HARNESS_MAIN, INCLUDE + "static int total;\nint seen(void) { return total++; }\n" + EDITABLE_API, id="local-name-reused"),
        pytest.param("static int bias = 2;\n#define SCALE(v) ((v) + bias)\n", INCLUDE + HARNESS_MAIN, INCLUDE + EDITABLE_API, id="header-object-unused-elsewhere"),
        pytest.param("int uses;\n" + PLAIN_SCALE, INCLUDE + HARNESS_MAIN, INCLUDE + "int used(void) { return uses++; }\n" + EDITABLE_API, id="external-object-used-elsewhere"),
        pytest.param("int later(int v);\n#define SCALE(v) later(v)\n", INCLUDE + HARNESS_MAIN, "int later(int other);\n" + INCLUDE + EDITABLE_API, id="other-parameter-name-before"),
        pytest.param(
            "typedef int pair[2];\nstatic const pair bias = {1, 2};\nstatic const int *const slot = (const int[1]){0};\n#define SCALE(v) ((v) + bias[0] + *slot)\n",
            INCLUDE + HARNESS_MAIN, INCLUDE + "int seen(void) { return bias[0] + steps[1] + *slot; }\n" + EDITABLE_API, id="constant-objects-read-elsewhere",
        ),
    ],
)
def test_a_header_definition_with_one_meaning_is_accepted(needs_cbmc, tmp_path, extra, harness, editable):
    assert _differences(tmp_path, extra, harness, editable) == []


@pytest.mark.parametrize(
    "extra, before, after, through",
    [
        pytest.param("", "#define SCALE(v) (v)\n", "", "differs at h.h:20", id="macro"),
        pytest.param("#define SCALE(v) ((v) + ((const struct cfg *)p)->first)\n", "struct cfg { int second; int first; };\n", "", "tag-cfg", id="struct-layout"),
        pytest.param("#define SCALE(v) ((v) + lim)\n", "static int lim;\n", "", "lim", id="file-local-here-only"),
        pytest.param(
            "#define SCALE(v) (v)\ninline int gap(int FIRST, int SECOND) { return low - high; }\n",
            "#define FIRST high\n#define SECOND low\n", "", "gap", id="swapped-parameters",
        ),
        pytest.param(FREE_SCALE + OPTIONAL_PART + "inline void put(int *p) { *p = 1; PART }\n", "#define PART *p = 2;\n", "", "put", id="longer-body"),
        pytest.param(OPTIONAL_PART + "#define SCALE(v) (*(PART const int *)&(v))\n", "#define PART volatile\n", "", None, id="volatile-read"),
        pytest.param(
            OPTIONAL_PART + "inline int zoom(int v) { return helper(v) PART; }\n#define SCALE(v) zoom(v)\n", "#define PART + 1\n", "", "zoom",
            id="behind-a-function-that-does-not-differ",
        ),
        pytest.param("static int own(int v);\n#define SCALE(v) own(v)\n", "", "static int own(int v) { return v; }\n", "own", id="function"),
        pytest.param("static int bias;\n#define SCALE(v) ((v) + bias)\n", "", "static int bias = 7;\n", "bias", id="initial-value"),
        pytest.param("struct cfg;\nstatic const struct cfg *cfg;\n#define SCALE(v) (int)((v) + sizeof(WIDE))\n", "#define WIDE signed char\n", "", None, id="type"),
        pytest.param("static int bias;\n#define SCALE(v) ((v) + bias)\n", "", "void set(void) { bias = 7; }\n", "bias", id="written-object"),
        pytest.param(
            "static int bias;\nstatic int *slot(void) { return &bias; }\n#define SCALE(v) ((v) + *slot())\n", "",
            "void set(void) { *slot() = 7; }\n", "slot", id="object-written-through-a-helper",
        ),
        pytest.param(
            "static int bias;\nstatic int *slot(void) { return &bias; }\nstatic int *outer(void) { return slot(); }\n#define SCALE(v) ((v) + *outer())\n",
            "", "void set(void) { *outer() = 7; }\n", "outer", id="object-written-through-two-helpers",
        ),
        pytest.param(
            "typedef const int lanes __attribute__((vector_size(16)));\nstatic lanes bias = {1, 2, 3, 4};\n#define SCALE(v) ((v) + bias[0])\n",
            "", "void set(void) { bias = (lanes){7}; }\n", "bias", id="written-vector-of-constant-elements",
        ),
        pytest.param("static int *const slot = (int[1]){0};\n#define SCALE(v) ((v) + *slot)\n", "", "void set(void) { *slot = 7; }\n", "slot", id="written-literal"),
        pytest.param("", "", "int spend(void) { return helper(0); }\n", "helper", id="helper-with-a-static-counter"),
    ],
)
def test_a_header_definition_with_two_meanings_is_reported(needs_cbmc, tmp_path, extra, before, after, through):
    harness = HARNESS_BEFORE + INCLUDE + "static int own(int v) { return v + 1; }\n" + HARNESS_MAIN
    found = _differences(tmp_path, extra, harness, before + INCLUDE + after + EDITABLE_API)
    assert len(found) == 1 and (through or "area") in found[0], found


def test_every_definition_that_uses_a_differing_name_is_listed(needs_cbmc, tmp_path):
    extra = "static int bias;\ninline int zoom(int v) { return v + bias; }\n#define SCALE(v) ((v) + bias)\n"
    found = _differences(tmp_path, extra, INCLUDE + HARNESS_MAIN, INCLUDE + "static int bias = 7;\n" + EDITABLE_API)
    assert [item.split(" ")[0] for item in found] == ["area", "zoom"] and all("it uses bias" in item for item in found), found


def test_a_symbol_that_one_table_lacks_is_reported(needs_cbmc, tmp_path):
    harness, editable = _tables(tmp_path, "", INCLUDE + HARNESS_MAIN, INCLUDE + EDITABLE_API)
    del editable[0].symbols["helper"]
    found = differing_definitions(harness, editable)
    assert len(found) == 1 and "it uses helper (h.c h.h:9, e0.c absent)" in found[0], found


def test_an_object_the_harness_changes_is_reported(needs_cbmc, tmp_path):
    extra = "static int bias = 5;\n#define SCALE(v) ((v) + bias)\n"
    harness = INCLUDE + "int main(void) { struct pt p = {1, 2}; bias = 0; return area(&p, B, 0); }\n"
    found = _differences(tmp_path, extra, harness, INCLUDE + EDITABLE_API)
    assert len(found) == 1 and found[0].startswith("bias (") and "main of h.c also uses it" in found[0], found


def test_two_editable_files_may_not_give_one_function_two_meanings(needs_cbmc, tmp_path):
    first = "inline int twice(int v) { return v + v; }\nint a(void) { return twice(1); }\n"
    moved = "\n\ninline int twice(int v) { return v + v; }\nextern inline int twice(int v);\nint b(void) { return twice(1); }\n"
    other = moved.replace("v + v;", "v + 1;")
    harness = "int main(void) { return 0; }\n"
    assert _differences(tmp_path, "", harness, first, moved) == []
    assert [item.split(" ")[0] for item in _differences(tmp_path, "", harness, first, other)] == ["twice"]


def _project(definition: str, source: str, harness_extra: str = "") -> InterfaceProject:
    harness = HARNESS_TEXT.replace("(strncasecmp(x, y, 1) == 0)", f"{ORACLE}(x, y)").replace("int main(", harness_extra + "int main(")
    return InterfaceProject(header=MACRO_HEADER.replace(API_LINE, API_LINE + definition), harness=harness, sources={SOURCE: source})


def _cbmc(project: InterfaceProject, tmp_path: Path):
    root = tmp_path / "project"
    return run_cbmc(make_context(load_spec(project.write(root)), root, tmp_path / "run", VerifyOptions()))


def test_an_editable_hook_of_a_header_oracle_never_passes(needs_cbmc, needs_clang, tmp_path):
    result = _cbmc(_project(HOOK_HEADER, EMITTING + CIRCULAR_HOOK + WRONG_BODY, HONEST_HOOK), tmp_path)
    assert result.outcome is Outcome.ERROR and "it uses hook" in result.summary, result.summary
    assert SHARED_DEFINITION_RULE_ID in {diagnostic.rule_id for diagnostic in result.diagnostics}
    assert result.details["shared_definition_problem"] == result.summary


def test_an_assumption_of_the_harness_does_not_change_the_meaning_of_a_header_function(needs_cbmc, needs_clang, needs_layout_tools, tmp_path):
    for source, outcome in ((RIGHT_BODY, Outcome.PASS), (WRONG_BODY, Outcome.FAIL)):
        project = _project(HELD_IN_A_STRUCT_HEADER, EMITTING + source, "static void assumed(char c) { LEANC_ASSUME(c != 'z'); }\n")
        project.harness = project.harness.replace("int r =", "assumed(x[0]);\n    int r =")
        result = _cbmc(project, tmp_path / outcome.value)
        assert result.outcome is outcome and "shared_definition_problem" not in result.details, result.summary


def test_editable_code_that_writes_an_object_of_the_oracle_never_passes(needs_cbmc, needs_clang, tmp_path):
    source = EMITTING + "static void open_up(void) { accept_all = 1; }\n" + WRONG_BODY.replace("{\n", "{\n    open_up();\n", 1)
    result = _cbmc(_project(STATE_HEADER, source), tmp_path)
    assert result.outcome is not Outcome.PASS, result.summary
    assert "open_up of src/nocase.c also uses it" in result.details["shared_definition_problem"]


def test_a_counterexample_wins_over_a_differing_definition(needs_cbmc, needs_clang, tmp_path):
    result = _cbmc(_project(HOOK_HEADER, EMITTING + BYTE_HOOK + WRONG_BODY, HONEST_HOOK), tmp_path)
    assert result.outcome is Outcome.FAIL and result.details["shared_definition_problem"], result.summary


@pytest.mark.parametrize(
    "definition, editable, used",
    [
        pytest.param(HOOK_HEADER, BYTE_HOOK, "hook", id="hook"),
        pytest.param(HOOK_HEADER.replace("{ return", "{ extern int hook(const char *x, const char *y); return"), BYTE_HOOK, "hook", id="block-scope-declaration"),
        pytest.param(STATE_HEADER, "", "accept_all", id="writable-object"),
        pytest.param(STATE_HEADER.replace("{ return", "{ extern int accept_all; return"), "", "accept_all", id="block-scope-object"),
        pytest.param(HELPED_STATE_HEADER, "", "accept_all", id="through-a-helper"),
        pytest.param(POINTED_STATE_HEADER, "", "accept_all", id="through-a-constant-pointer"),
        pytest.param(LITERAL_STATE_HEADER, "", "accept_all", id="literal-behind-a-constant-pointer"),
        pytest.param(COUNTING_HEADER, "", "spent", id="helper-with-a-static-counter"),
        pytest.param(POINTER_TABLE_HEADER, "", "names", id="table-of-writable-pointers"),
        pytest.param(PASTED_NAME_HEADER, "", "is_zero", id="honest-name-built-with-a-paste"),
        pytest.param(PASTED_INLINE_HEADER, "", "accept_all", id="inline-function-named-by-a-paste"),
        pytest.param(CONST_TYPEDEF_HEADER, "", "wants", id="honest-array-of-a-const-typedef"),
    ],
)
def test_an_emitted_header_inline_function_may_not_reach_an_editable_copy(needs_clang, tmp_path, definition, editable, used):
    result = _project(definition, EMITTING + editable + RIGHT_BODY).integrity(tmp_path)
    assert result.outcome is Outcome.FAIL and rules(result) == {"SYMBOL_OVERRIDE"}, result.summary
    assert f"body reaches '{used}'" in messages(result, "SYMBOL_OVERRIDE")[0]


@pytest.mark.parametrize(
    "body_in_the_header, refused",
    [
        (False, {"SYMBOL_OVERRIDE": ["defines function __builtin_popcount()", "body reaches '__builtin_popcount'"]}),
        (True, {"TOOL_DIVERGENCE": ["defines function __builtin_popcount(), a compiler built-in"]}),
    ],
    ids=["editable-body", "header-body"],
)
def test_the_body_of_a_built_in_an_emitted_header_function_calls_is_refused(needs_clang, tmp_path, body_in_the_header, refused):
    header, editable = BUILTIN_HEADER, BUILTIN_BODY
    if body_in_the_header:
        header, editable = header.replace(BUILTIN_DECLARATION, BUILTIN_BODY), ""
    result = _project(header, EMITTING + editable + RIGHT_BODY).integrity(tmp_path)
    assert result.outcome is Outcome.FAIL and rules(result) == set(refused), result.summary
    for rule, named in refused.items():
        found = messages(result, rule)
        assert len(found) == len(named) and all(any(text in message for message in found) for text in named), found


@pytest.mark.parametrize(
    "definition, source",
    [
        pytest.param(HOOK_HEADER, HEADER_LINE + BYTE_HOOK, id="not-emitted"),
        pytest.param(LOCAL_NAME_HEADER, EMITTING + "static int seen;\n", id="local-variable-of-the-same-name"),
        pytest.param(CONSTANT_HEADER, EMITTING, id="constant-and-helper"),
        pytest.param(STATE_HEADER.replace("inline int", "int"), HEADER_LINE, id="not-inline"),
    ],
)
def test_honest_header_definitions_pass_integrity(needs_clang, tmp_path, definition, source):
    result = _project(definition, source + RIGHT_BODY).integrity(tmp_path)
    assert result.outcome is Outcome.PASS, result.summary + str(messages(result, "SYMBOL_OVERRIDE"))
