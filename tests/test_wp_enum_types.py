from __future__ import annotations

import subprocess
from dataclasses import replace
from pathlib import Path

import pytest
from wp_support import compare_with_the_enums_of_the_code, compare_without_proving, make_project

from leanc.backends.syntax_trees import AST_DUMP_FLAGS
from leanc.backends.wp import run_wp
from leanc.backends.wp.argv import ENUM_TYPES_FLAG, GCC_ENUM_TYPES, INT_ENUM_TYPES, build_typing_argv
from leanc.backends.wp.clang_agreement import ENUM_TYPE_READ_AS_INT
from leanc.backends.wp.gate import _WpRun
from leanc.backends.wp.installation import tool_path
from leanc.backends.wp.model_gaps import (
    ENUM_CONSTANT, ENUM_CONSTANT_RULE_ID, ENUM_TYPES_DIR, ENUMS_READ_AS_ONE, TYPE_INSIDE, WORD_OF_CLANG, ModelGap,
)
from leanc.backends.wp.verdict import Verdict, first_stop
from leanc.foundation.runner import Limits, ProcResult
from leanc.foundation.status import Outcome
from leanc.rules.clang_tree import RefusedCode, parsed_tree
from leanc.rules.enum_operands import names_an_enum_type, with_constants_of_the_enum_type
from leanc.toolchain.context import BackendContext
from leanc.toolchain.framac import find_framac
from leanc.toolchain.tools import find_clang

ENUMS = """\
enum { PLAIN = 4, NEXT = PLAIN - 8 < 0 };
enum tag
{
# 7 "modes{.def" 1
  TAGGED = 1,
# 5 "unit.c" 2
  LAST };
enum { HIGH = 0xffffffffu, BELOW_HIGH = 1 };
enum { SIGNED = -1, BESIDE_SIGNED = 1 };
enum { MIXED = -1, ABOVE_INT = 0xffffffffu, BESIDE_MIXED = 1 };
enum { WIDE = 0x1ffffffffll, BESIDE_WIDE = 1 };
enum __attribute__((packed)) tight { TIGHT = 1, TIGHTEST = 200 };
typedef enum { CLOSED = 1 } __attribute__((packed)) closed;
enum { SUFFIXED = 8u, BELOW_ZERO = SUFFIXED - 9 < 0, SPELLED = ',', SHIFTED = 1ul << SUFFIXED, MEASURED = sizeof(long) };
"""
AS_WRITTEN, LIKE_GCC = 0, 1
VALUES = {
    "PLAIN - 5 < 0": (1, 0),
    "NEXT": (1, 0),
    "0 - TAGGED < 0": (1, 0),
    "BELOW_HIGH - 2 < 0": (1, 0),
    "BESIDE_SIGNED - 2 < 0": (1, 1),
    "sizeof(BESIDE_MIXED)": (4, 8),
    "sizeof(BESIDE_WIDE)": (4, 8),
    "sizeof(TIGHT)": (4, 1),
    "sizeof(CLOSED)": (4, 1),
    "TIGHT - 2 < 0": (1, 1),
    "SUFFIXED - 9 < 0": (1, 0),
    "BELOW_ZERO": (1, 0),
    "SPELLED - 45 < 0": (1, 0),
    "SHIFTED - 257 < 0": (1, 0),
    "MEASURED - 9 < 0": (1, 0),
}
HEADER = "enum mode { OFF, ON, MODES };\nint add(int a, int b);\n"
CONSTANTS = "enum { CELLS = 8, EMPTY = 0 };\n"
READ_ALIKE = {
    "no enum": ("int add(int a, int b) { return a + b; }\n", INT_ENUM_TYPES),
    "constants": (CONSTANTS + "int add(int a, int b) { return a < CELLS ? a - CELLS : -CELLS; }\n", INT_ENUM_TYPES),
    "constants of every spelling": (
        "enum { SUFFIXED = 8u, SPELLED = ',', SHIFTED = 1 << SUFFIXED, MEASURED = sizeof(int) };\n"
        "int add(int a, int b) { return a < SUFFIXED ? a - SHIFTED + SPELLED : b - MEASURED; }\n",
        INT_ENUM_TYPES,
    ),
    "a constant above int": ("enum { ABOVE_INT = 0xffffffffu };\nint add(int a, int b) { return a + b; }\n", GCC_ENUM_TYPES),
    "a switch": (
        '#include "add.h"\nint add(int a, int b) { enum mode m = a; switch (m) { case ON: return b & ON; default: return m < MODES; } }\n',
        GCC_ENUM_TYPES,
    ),
    "a cast bound": (
        '#include "add.h"\nenum mode kept;\nint add(int a, int b) { int seen[MODES] = {0}; for (int i = 0; i < (int)MODES; i++) { seen[i] = b; } return seen[a == ON]; }\n',
        GCC_ENUM_TYPES,
    ),
}
TYPES_CLANG_DOES_NOT_READ = {
    "a contract": "/*@ requires a == (enum mode)-1; */\n",
    "a macro of a contract": "#define KIND enum mode\n",
    "a macro on two lines": "#define KIND \\\n    enum mode\n",
    "a macro that starts with a digraph": "%:define KIND enum mode\n",
    "a macro with a split word": "#define KIND en\\\num mode\n",
}
ENUM_TYPES_ONLY_FRAMA_C_SHOWS = {
    "a pasted word": ("enum", "#define JOIN(a, b) a##b\n", "JOIN(en, um) mode"),
    "a type of Frama-C's library": ("idtype_t", "#include <sys/wait.h>\n", "idtype_t"),
}
NAMES_NO_TYPE = {
    "no enum": 'const char *enumerate(void) { return "enumeration"; }',
    "a word of a literal": 'const char *s = "enum u";',
    "constants": "enum { A = 1, B = 3u };\nenum tag { C = ',', D = sizeof \"};\", E = '\\'' };\nint f(void) { return A; }",
}
NAMES_A_TYPE = {
    "an object": "enum { A, B } x;",
    "a tag": "enum u { A, B };\nint f(enum u x) { return x; }",
    "a typedef": "typedef enum { A, B } u;",
    "a constant of a cast": "enum u { A };\nenum { B = (enum u)0 - 1 > 0 };",
    "a definition that a literal seems to end": "enum { A = '\"' } x; const char *s = \"};\";",
    "a line with an open quote": "enum { A } x; const char *s = \"??/\"};\";",
}
IN_THE_SOURCE = {
    "a bound": "return a < MODES;",
    "a sum": "return a + ON;",
    "a difference": "return OFF - 1 < 0;",
    "a negation": "return a < -ON;",
    "a choice": "return (a ? ON : -1) < 0;",
    "a type": "__typeof__(ON) x = a; return x < 0;",
    "an array size": "char t[OFF - 1 < 0 ? 1 : 8]; t[0] = 0; return t[0] + sizeof t;",
}
READ_AS_IN_THE_BUILD = {
    "an alias, a sum and a mask": "enum bits { R = 1, W = 2, ALL = R | W, SEVENTH = R + 6, COUNT = SEVENTH - R + 1, SAME = ON };",
    "negative constants": "enum error { NONE, FAILED = -1, WORST = FAILED - 1, KEPT = ~7 };",
    "a size, a character and a choice": "enum { ROOM = 4 * sizeof(int), TAB = '\\t', SIDE = ROOM > 4 ? 64 : 32, SET = !ROOM, IS_SET = (_Bool)ROOM };",
    "a type of every size": (
        "enum __attribute__((packed)) tight { LOW = -1, HIGH = 200 };\ntypedef enum { CLOSED = 255 } __attribute__((packed)) closed;\n"
        "enum { ABOVE_INT = 0xffffffffu, WIDE = 1ul << 40, BELOW = -1 };\nenum { WIDEST = 0xffffffffffffffff };"
    ),
    "a cast constant": "enum { BACK = ((int)OFF - (int)MODES) / 2, UP = ON, DOWN = -(int)UP };",
    "constants of both libraries": "#include <pthread.h>\n#include <unistd.h>\nenum { PAGE = _SC_PAGESIZE, STATE = PTHREAD_CREATE_DETACHED };",
}
MISREAD_BY_THE_RULES_OF_GCC = {
    "a quotient": "enum { BACK = (OFF - MODES) / 2 };",
    "an error code": "enum { FULL = OFF - 1 };",
    "a choice": "enum size { CELLS = 8, USED = 10, LEFT = CELLS > USED - 11 ? 4 : 400 };",
    "a checked difference": '_Static_assert(OFF - ON < 0, "");',
}
MISREAD_BY_FRAMA_C_ONLY = {
    "a constant of its own enum": ("enum step { STAY, UP = ON, DOWN = -UP };", "DOWN = -1"),
    "a size": ("enum { CELL = sizeof(int), BELOW = -CELL };", "BELOW = -4"),
    "an attribute in front of the enum": ("typedef __attribute__((packed)) enum { NONE, FULL = 200 } level;", "the enum type of NONE is unsigned int"),
    "a constant counted out of a packed type": ("enum __attribute__((packed)) { TOP = 255, OVER };", "OVER = 256"),
}
FRAMA_C_HAS_ANOTHER_ENUM = {
    "a constant": ("#include <netinet/in.h>", "enum mode m = a; return m == IPPROTO_MAX;", "IPPROTO_MAX = 263"),
    "a constant without an enum type": ("#include <netinet/in.h>", "return a == IPPROTO_MAX;", "IPPROTO_MAX = 263"),
    "a constant of a contract": ("#include <netinet/in.h>\n/*@ ensures \\result == IPPROTO_MAX; */\nint other(int c);", "return a;", "IPPROTO_MAX = 263"),
    "a type": ("#define _XOPEN_SOURCE 700\n#include <regex.h>", "reg_errcode_t kept = a; return kept < 0;", "the enum type of reg_errcode_t is int"),
}
OUTER_TYPES = "struct tag { int kept; };\nenum { CELLS = 8 };\n"
INSIDE = {
    "a qualified struct": "int add(int a, int b) { const struct tag { unsigned char kept; }; struct tag t; t.kept = a; return t.kept + b; }",
    "a qualified enum": "int add(int a, int b) { enum tag { LOW = -1, HIGH } const; return a + b; }",
    "a union beside other declarations": "int add(int a, int b) { int c = 0; union tag { int x; } u = { a }; return u.x + b + c; }",
    "a struct with an attribute": "int add(int a, int b) { struct __attribute__((packed)) tag { char c; } t = { 1 }; return a + b + t.c; }",
    "constants": "int add(int a, int b) { enum { LAST = CELLS, CELLS = 3 }; return LAST + a + b; }",
    "a struct inside an unnamed one": "int add(int a, int b) { struct { struct tag { char c; } t; } s = {{ 1 }}; return a + b + s.t.c; }",
    "a condition": "int add(int a, int b) { if (sizeof(struct tag { char c; }) == 1) { a++; } return a + b; }",
    "a loop": "int add(int a, int b) { for (struct tag { int n; } i = { 0 }; i.n < 1; i.n++) { a++; } return a + b; }",
    "a cast": "int add(int a, int b) { return (int)(enum { LOW, HIGH })a + b; }",
    "a compound literal": "int add(int a, int b) { return (struct tag { int c; }){ a }.c + b; }",
    "a size at file scope": "extern int table[sizeof(struct other { char c; })]; int add(int a, int b) { return a + b; }",
    "a parameter": "int sub(struct tag { char c; } *p); int add(int a, int b) { return a + b; }",
    "a parameter of a pointer": "typedef int (*run)(enum { LOW } a); int add(int a, int b) { return a + b; }",
    "a parameter of the old style": "static int sub(p) struct tag { char c; } *p; { return p->c; } int add(int a, int b) { return a + b; }",
    "a return type": "static enum { LOW, HIGH } sub(void) { return HIGH; } int add(int a, int b) { return a + b; }",
    "a pragma behind the word": (
        "int add(int a, int b) { if (sizeof(struct\n#pragma GCC diagnostic push\ntag { char c; }) == 1) { a++; } return a + b; }\n#pragma GCC diagnostic pop"
    ),
}
RESOLVED_BY_FRAMA_C = (
    "struct tag { struct part { int x; } part; enum { FIRST, LAST } end; } whole;\ntypedef struct tag tag;\nconst char *shown = \"(struct a {\";\n"
    "int add(int a, int b) { struct tag t = whole; struct { char c; } v = { 1 }; typedef unsigned char small; small s = 1;\n"
    "  { int LAST = 3; a = LAST - LAST + sizeof(union { char c; }) - 1; } return t.part.x * 0 + v.c + s - 2 + a + b; }\n"
)
RESOLVED_OTHERWISE_BY_FRAMA_C = {
    "a qualifier in front": ("int x) { const struct t { char c; };", "sizeof(struct t)", 1, 4),
    "a qualifier behind": ("int x) { struct t { char c; } const;", "sizeof(struct t)", 1, 4),
    "an attribute": ("int x) { struct t { char c; } __attribute__((packed));", "sizeof(struct t)", 1, 4),
    "a condition": ("int x) { if (sizeof(struct t { char c; }) == 1) { x = 0; }", "sizeof(struct t)", 4, 1),
    "a parameter": ("struct t { char c; } *p, int x) {", "sizeof(struct t)", 1, 4),
    "a constant defined again": ("int x) { enum { LAST = N, N = 1 };", "LAST", 8, 1),
}
HEADER_WORDS = {
    "a call at the end of a scope": ("cleanup", "static inline int own(int a) { int kept __attribute__((cleanup(drop))) = a; return kept; }"),
    "a signature": ("__PRETTY_FUNCTION__", "static inline int own(int a) { return a + (__PRETTY_FUNCTION__[0] == 'i'); }"),
}
BOUNDED_H = "/*@ requires -7 <= a <= 7; assigns \\nothing; ensures \\result == {result}; */\nint add(int a, int b);\n"
UNGUARDED_C = CONSTANTS + "int add(int a, int b) { char seen[CELLS] = {0}; if (a < CELLS) { seen[a] = 1; } return a + 0 * b; }\n"
GUARDED_C = UNGUARDED_C.replace("a < CELLS", "a >= 0 && a < CELLS")
BELOW_ZERO_C = CONSTANTS + "int add(int a, int b) { return 0 * (a + b) + (CELLS - 9 < 0); }\n"


def _runs(argv: list[str], path: list[str]) -> bool:
    return subprocess.run(argv, env={"PATH": path}, capture_output=True, text=True, timeout=60, check=False).returncode == 0


def _clang_accepts(unit: Path) -> bool:
    return _runs([str(find_clang()), "-fsyntax-only", "-w", str(unit)], "/usr/bin")


def _frama_c_accepts(unit: Path, enum_types: str) -> bool:
    framac = find_framac()
    return _runs(build_typing_argv(framac, unit, enum_types), tool_path(framac))


def _with_values(tmp_path: Path, text: str, column: int) -> Path:
    unit = tmp_path / "values.i"
    checks = (f"char check_{number}[({code}) == {values[column]} ? 1 : -1];\n" for number, (code, values) in enumerate(VALUES.items()))
    unit.write_text(text + "".join(checks))
    return unit


def _with_frama_c_types(tmp_path: Path, text: str) -> str:
    unit = tmp_path / "unit.i"
    unit.write_text(text)
    argv = [str(find_clang()), "-w", *AST_DUMP_FLAGS, str(unit)]
    tree = subprocess.run(argv, capture_output=True, text=True, timeout=60, check=True).stdout
    return with_constants_of_the_enum_type(parsed_tree(tree), text)


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_the_written_out_enum_types_give_clang_the_constants_of_frama_c(tmp_path):
    written_out = _with_frama_c_types(tmp_path, ENUMS)
    assert written_out.count("\n") == ENUMS.count("\n")
    assert _clang_accepts(_with_values(tmp_path, ENUMS, AS_WRITTEN)) and _clang_accepts(_with_values(tmp_path, written_out, LIKE_GCC))
    for enum_types, own, other in ((GCC_ENUM_TYPES, LIKE_GCC, AS_WRITTEN), (INT_ENUM_TYPES, AS_WRITTEN, LIKE_GCC)):
        assert _frama_c_accepts(_with_values(tmp_path, ENUMS, own), enum_types)
        assert not _frama_c_accepts(_with_values(tmp_path, ENUMS, other), enum_types)


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("text", ["int f(int x) { return (enum { A })x > 0; }", "int f(enum p { A } x) { return x; }", "enum <% A %>;"])
def test_an_enum_type_the_tree_does_not_place_is_refused(tmp_path, text):
    with pytest.raises(RefusedCode):
        _with_frama_c_types(tmp_path, text)


def _read(tmp_path: Path, src: str, header: str = HEADER) -> tuple[_WpRun, Verdict | None]:
    ctx = make_project(tmp_path, header=header, src=src)
    ctx.spec.compile.flags += ["-g3", "-O2", "-pedantic-errors", "-Weverything", "-Werror=fixed-enum-extension"]
    gate = _WpRun(ctx)
    gate.raw_root.mkdir(parents=True)
    gate.limits = Limits(timeout_s=60)
    return gate, first_stop(gate._read_inputs, gate._read_syntax_trees, gate._preprocess_with_clang, gate._read_clang_code)


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize(("src", "enum_types"), READ_ALIKE.values(), ids=READ_ALIKE)
def test_frama_c_is_told_to_read_constants_as_int_unless_an_enum_type_is_used(tmp_path, src, enum_types):
    gate, stop = _read(tmp_path, src)
    assert (stop, gate.enum_types, gate.code_gaps) == (None, enum_types, [])


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("line", TYPES_CLANG_DOES_NOT_READ.values(), ids=TYPES_CLANG_DOES_NOT_READ)
def test_an_enum_type_only_a_contract_can_name_keeps_the_types_of_gcc(tmp_path, line):
    gate, _ = _read(tmp_path, '#include "add.h"\nint add(int a, int b) { return a + b; }\n', HEADER.replace("int add(", f"{line}int add("))
    assert (gate.enum_types, gate.code_gaps) == (GCC_ENUM_TYPES, [])
    gate, _ = _read(tmp_path / "comment", '#include "add.h"\n/* any enum mode */ int add(int a, int b) { return a + b; }\n')
    assert gate.enum_types == INT_ENUM_TYPES


@pytest.mark.usefixtures("needs_framac", "needs_clang")
@pytest.mark.parametrize(("name", "lines", "spelled"), ENUM_TYPES_ONLY_FRAMA_C_SHOWS.values(), ids=ENUM_TYPES_ONLY_FRAMA_C_SHOWS)
def test_an_enum_type_only_the_expanded_contract_shows_is_an_error_when_enums_are_read_as_int(tmp_path, name, lines, spelled):
    def summary(contract: str, enum_types: str) -> str | None:
        header = f"enum mode {{ OFF }};\n{lines}/*@ requires a == {contract}; */\nint add(int a, int b);\n"
        ctx = make_project(tmp_path / f"{enum_types}-{len(contract)}", header=header, src='#include "add.h"\nint add(int a, int b) { return a; }\n')
        verdict = compare_without_proving(ctx, enum_types)
        return verdict and verdict.summary

    assert ENUM_TYPE_READ_AS_INT.format(name) in summary(f"({spelled})-1", INT_ENUM_TYPES)
    assert summary(f"({spelled})-1", GCC_ENUM_TYPES) is None and summary("OFF", INT_ENUM_TYPES) is None


@pytest.mark.parametrize("text", NAMES_NO_TYPE.values(), ids=NAMES_NO_TYPE)
def test_definitions_of_constants_and_literals_name_no_enum_type(text):
    assert not names_an_enum_type(text)


@pytest.mark.parametrize("text", NAMES_A_TYPE.values(), ids=NAMES_A_TYPE)
def test_every_use_of_an_enum_as_a_type_is_found(text):
    assert names_an_enum_type(text)


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("statements", IN_THE_SOURCE.values(), ids=IN_THE_SOURCE)
def test_a_constant_of_a_used_enum_type_that_frama_c_computes_otherwise_is_a_gap(tmp_path, statements):
    used = "enum mode kept;\n"
    in_source = f'#include "add.h"\n{used}\nint add(int a, int b)\n{{ {statements} }}\n'
    assert _read(tmp_path, in_source)[0].code_gaps == [("src/impl.c", 4, ENUM_CONSTANT, ENUM_CONSTANT_RULE_ID)]
    in_header = f"{HEADER}{used}static inline int own(int a) {{ {statements} }}\n"
    gate, _ = _read(tmp_path / "header", '#include "add.h"\nint add(int a, int b) { return own(a) + b; }\n', in_header)
    assert gate.code_gaps == [("include/add.h", 4, ENUM_CONSTANT, ENUM_CONSTANT_RULE_ID)]


@pytest.mark.usefixtures("needs_clang")
def test_a_difference_outside_every_function_is_a_gap_of_the_file(tmp_path):
    gate, _ = _read(tmp_path, '#include "add.h"\nenum mode kept;\nchar table[OFF - 1 < 0 ? 1 : 8];\nint add(int a, int b) { return table[a]; }\n')
    assert gate.code_gaps == [("src/impl.c", None, ENUM_CONSTANT, ENUM_CONSTANT_RULE_ID)] and str(gate.code_gaps[0]) == f"src/impl.c: {ENUM_CONSTANT}"
    assert str(ModelGap(None, None, "why", "rule")) == "why"


@pytest.mark.usefixtures("needs_clang")
def test_an_enum_type_defined_in_an_expression_is_a_gap(tmp_path):
    gate, stop = _read(tmp_path, "int add(int a, int b) { return sizeof(enum { ONE }) + a + b; }\n")
    assert (stop, gate.code_gaps) == (None, [("src/impl.c", 1, TYPE_INSIDE, "type-inside")])


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("failing_run", range(3), ids=["tree", "as written", "as Frama-C reads it"])
def test_an_enum_step_that_times_out_is_a_timeout(tmp_path, monkeypatch, failing_run):
    real, runs = BackendContext.run, []

    def run(ctx: BackendContext, argv: list[str], **kwargs) -> ProcResult:
        proc = real(ctx, argv, **kwargs)
        runs.extend([argv] if ENUM_TYPES_DIR in argv[-1] else [])
        return replace(proc, timed_out=True) if len(runs) == failing_run + 1 else proc

    monkeypatch.setattr(BackendContext, "run", run)
    _, stop = _read(tmp_path, '#include "add.h"\nint add(int a, int b) { enum mode m = a; return m + b; }\n')
    assert stop.outcome is Outcome.TIMEOUT and "timed out" in stop.summary


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize(("word", "line"), HEADER_WORDS.values(), ids=HEADER_WORDS)
def test_a_word_of_a_header_that_clang_alone_applies_is_a_gap(tmp_path, word, line):
    header = f"static inline void drop(int *p) {{ *p = 0; }}\n#define UNUSED {word}\n{line}\nint add(int a, int b);\n"
    gate, stop = _read(tmp_path, '#include "add.h"\nint add(int a, int b) { return own(a) + b; }\n', header)
    assert stop is None
    assert gate.code_gaps == [("include/add.h", 3, WORD_OF_CLANG.format(word), "front-end-word")]


@pytest.mark.usefixtures("needs_framac", "needs_clang")
@pytest.mark.parametrize(
    ("src", "result", "outcome"),
    [(UNGUARDED_C, "a", Outcome.INCONCLUSIVE), (GUARDED_C, "a", Outcome.PASS), (BELOW_ZERO_C, "0", Outcome.INCONCLUSIVE)],
    ids=["unguarded", "guarded", "below zero"],
)
def test_a_proof_reads_the_constants_of_an_enum_as_int(tmp_path, src, result, outcome):
    res = run_wp(make_project(tmp_path, header=BOUNDED_H.format(result=result), src=f'#include "add.h"\n{src}'))
    assert res.outcome is outcome, res.summary
    argvs = [run.argv for run in res.invocations if run.tool == "frama-c"]
    assert argvs and all(argv[argv.index(ENUM_TYPES_FLAG) + 1] == INT_ENUM_TYPES for argv in argvs)


def _compared(tmp_path: Path, lines: str, statements: str = "enum mode m = a; return m == ON;") -> tuple[_WpRun, Verdict | None]:
    header = HEADER.replace("int add(", f"{lines}\nint add(")
    return compare_with_the_enums_of_the_code(
        make_project(tmp_path, header=header, src=f'#include "add.h"\nint add(int a, int b)\n{{ {statements} }}\n')
    )


@pytest.mark.usefixtures("needs_framac", "needs_clang")
@pytest.mark.parametrize("lines", READ_AS_IN_THE_BUILD.values(), ids=READ_AS_IN_THE_BUILD)
def test_an_enum_frama_c_reads_as_the_build_does_is_accepted(tmp_path, lines):
    gate, stop = _compared(tmp_path, lines)
    assert (stop, gate.enum_types, gate.code_gaps) == (None, GCC_ENUM_TYPES, [])
    checked = (gate.work / "agreement" / "0" / "frama-c-enum-check.i").read_text()
    assert '"ON = 1");' in checked and '"the enum type of mode is unsigned int");' in checked


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("lines", MISREAD_BY_THE_RULES_OF_GCC.values(), ids=MISREAD_BY_THE_RULES_OF_GCC)
def test_a_constant_that_the_type_of_an_enum_changes_is_a_gap_where_it_is_defined(tmp_path, lines):
    gate, stop = _read(tmp_path, '#include "add.h"\nint add(int a, int b) { enum mode m = a; return m == ON; }\n', HEADER + lines)
    assert stop is None and gate.code_gaps == [("include/add.h", 3, ENUM_CONSTANT, ENUM_CONSTANT_RULE_ID)]


@pytest.mark.usefixtures("needs_framac", "needs_clang")
@pytest.mark.parametrize(("lines", "by_clang"), MISREAD_BY_FRAMA_C_ONLY.values(), ids=MISREAD_BY_FRAMA_C_ONLY)
def test_an_enum_that_frama_c_reads_otherwise_is_an_error(tmp_path, lines, by_clang):
    gate, stop = _compared(tmp_path, lines)
    assert gate.code_gaps == [] and stop.outcome is Outcome.ERROR
    assert f"src/impl.c at include/add.h:2 (clang: {by_clang})" in stop.summary


@pytest.mark.usefixtures("needs_framac", "needs_clang")
@pytest.mark.parametrize(("lines", "statements", "by_clang"), FRAMA_C_HAS_ANOTHER_ENUM.values(), ids=FRAMA_C_HAS_ANOTHER_ENUM)
def test_an_enum_that_the_two_c_libraries_define_otherwise_is_an_error(tmp_path, lines, statements, by_clang):
    _, stop = _compared(tmp_path, lines, statements)
    assert stop.outcome is Outcome.ERROR and f"(clang: {by_clang})" in stop.summary


@pytest.mark.usefixtures("needs_framac", "needs_clang")
@pytest.mark.parametrize("change", [{"timed_out": True}, {"exit_code": 2, "stdout": "[kernel] User Error: no place"}, {"output_truncated": True}])
def test_without_an_answer_of_frama_c_about_the_enums_there_is_no_verdict(tmp_path, monkeypatch, change):
    real = _WpRun.invoke

    def invoke(gate: _WpRun, name: str, *args, **kwargs) -> ProcResult:
        proc = real(gate, name, *args, **kwargs)
        return replace(proc, **change) if name.startswith("frama-c-enum-check") else proc

    monkeypatch.setattr(_WpRun, "invoke", invoke)
    _, stop = _compared(tmp_path, "")
    assert stop.outcome is (Outcome.TIMEOUT if "timed_out" in change else Outcome.ERROR)


@pytest.mark.usefixtures("needs_framac", "needs_clang")
@pytest.mark.parametrize(("defined", "merged"), [("enum __attribute__((packed)) level", True), ("enum level", False)])
def test_two_enums_that_frama_c_merges_and_clang_sizes_otherwise_are_a_gap(tmp_path, defined, merged):
    source = '#include "add.h"\n%s { NONE, FULL };\nint %s(int a, int b) { enum level kept = (enum level)a; return (int)kept + b; }\n'
    ctx = make_project(tmp_path, header=HEADER, src=source % ("enum level", "add"))
    Path(ctx.snapshot_dir, "src/other.c").write_text(source % (defined, "sub"))
    ctx.spec.sources.editable.append("src/other.c")
    gate, stop = compare_with_the_enums_of_the_code(ctx)
    assert gate.code_gaps == ([("src/other.c", None, ENUMS_READ_AS_ONE.format("NONE, FULL"), "enums-read-as-one")] if merged else []) and stop is None


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("source", INSIDE.values(), ids=INSIDE)
def test_a_type_that_is_not_defined_at_file_scope_is_a_gap(tmp_path, source):
    gate, stop = _read(tmp_path, f'#include "add.h"\n{OUTER_TYPES}\n{source}\n')
    assert stop is None and ("src/impl.c", 5, TYPE_INSIDE, "type-inside") in gate.code_gaps
    in_header = source.replace("int add(", "static inline int own(")
    gate, _ = _read(tmp_path / "header", '#include "add.h"\nint add(int a, int b) { return own(a, b); }\n', f"{HEADER}{OUTER_TYPES}{in_header}\n")
    assert ("include/add.h", 5, TYPE_INSIDE, "type-inside") in gate.code_gaps


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_types_and_names_that_frama_c_resolves_as_clang_does_are_accepted(tmp_path):
    ctx = make_project(tmp_path, header=HEADER, src=f'#include "add.h"\n#include <stdio.h>\n{RESOLVED_BY_FRAMA_C}')
    gate, stop = compare_with_the_enums_of_the_code(ctx)
    assert (stop, gate.code_gaps) == (None, [])


@pytest.mark.usefixtures("needs_framac", "needs_clang")
@pytest.mark.parametrize(("inside", "read", "in_the_build", "by_frama_c"), RESOLVED_OTHERWISE_BY_FRAMA_C.values(), ids=RESOLVED_OTHERWISE_BY_FRAMA_C)
def test_frama_c_takes_another_type_or_value_for_one_defined_inside(tmp_path, inside, read, in_the_build, by_frama_c):
    unit = tmp_path / "unit.i"
    for value in (in_the_build, by_frama_c):
        unit.write_text(f'struct t {{ int a; }};\nenum {{ N = 8 }};\nint f({inside} _Static_assert({read} == {value}, ""); return x; }}\n')
        assert (_clang_accepts(unit), _frama_c_accepts(unit, INT_ENUM_TYPES)) == (value == in_the_build, value == by_frama_c)
