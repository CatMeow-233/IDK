from __future__ import annotations

import pytest
from enum_operand_support import SOURCE, converted, enum_context

from leanc.backends.cbmc.execution import ToolProblem

HEAD = f'# 1 "{SOURCE}"\n'
IN_A_LIBRARY = f'{HEAD}# 1 "/usr/include/library.h" 1 3 4\n'
STEP = "typedef int (*step)(int);\nstatic int cut(unsigned char x) { return x; }\n"
CAST = "{ return (step)cut; }"
KEPT = {
    "called": f"static step f(void) {CAST} step g(void) {{ return f(); }}",
    "called_by_a_called_one": f"static step f(void); static step g(void) {{ return f(); }} static step f(void) {CAST} step h(void) {{ return g(); }}",
    "address_in_a_table": f"static step f(void) {CAST} static step (*const all[])(void) = {{f}};",
    "address_in_a_section": f'static step f(void) {CAST} __attribute__((used, section("steps"))) static step (*const one)(void) = &f;',
    "constructor": f"__attribute__((constructor)) static step f(void) {CAST}",
    "destructor_of_a_declaration": f"static step f(void) __attribute__((destructor)); static step f(void) {CAST}",
    "constructor_of_a_pragma": f"#pragma clang attribute push(__attribute__((constructor)), apply_to = function)\nstatic step f(void) {CAST}\n#pragma clang attribute pop",
    "used": f"static step f(void) __attribute__((used)) {CAST}",
    "retained": f"__attribute__((retain)) static step f(void) {CAST}",
    "section": f'__attribute__((section("steps"))) static step f(void) {CAST}',
    "alias": f'static step f(void) {CAST} step g(void) __attribute__((alias("f")));',
    "alias_in_two_strings": f'static step far(void) {CAST} step g(void) __attribute__((alias("f" "ar")));',
    "label_of_its_own": f'static step f(void) __asm__("im" "pl"); static step f(void) {CAST} step g(void) __asm__("impl"); step h(void) {{ return g(); }}',
    "label_of_another": f'static step far(void) {CAST} step h(void) {{ step g(void) __asm__("f" "ar"); return g(); }}',
    "resolver": f'typedef step (*choice)(void); static step one(void); static choice f(void) {{ (void)(step)cut; return one; }} step g(void) __attribute__((ifunc("f")));',
    "resolver_in_two_strings": 'typedef step (*choice)(void); static step one(void); static choice far(void) { (void)(step)cut; return one; } step g(void) __attribute__((ifunc("f" "ar")));',
    "cleanup": "static void f(int *p) { step s = (step)cut; *p = s(*p); } int g(void) { __attribute__((cleanup(f))) int x = 1; return x; }",
    "assembly": f'static step f(void) {CAST} __asm__(".globl g\\ng: jmp f");',
    "assembly_in_a_function": f'static step f(void) {CAST} void g(void) {{ __asm__("call f"); }}',
    "size": f"static step f(void) {CAST} _Static_assert(sizeof(f()) == 8, \"\");",
    "old_style": "static step f(x) int x; { return x ? (step)cut : 0; }",
    "name_outside_ascii": f"static step größe(void) {CAST} step g(void) {{ return größe(); }}",
    "name_with_a_dollar": f"static step f$x(void) {CAST} step g(void) {{ return f$x(); }}",
    "called_by_a_name_outside_ascii": f"static step f(void) {CAST} static step größe(void) {{ return f(); }} step g(void) {{ return größe(); }}",
    "not_static": f"inline step f(void) {CAST}",
    "static_in_its_declaration_only": f"static step f(void); step f(void) {CAST}",
}
TABLE_BEFORE_EVERY_BODY = (
    "typedef int (*step)(int); static step f(void); step (*const all[])(void) = {f};\n"
    f"static int cut(unsigned char x) {{ return x; }} static step f(void) {CAST}\n"
)
LEFT_OUT = {
    "inline": f"static inline __attribute__((always_inline, unused)) step f(void) {CAST}",
    "called_by_nobody_who_runs": f"static step f(void) {CAST} static step g(void) {{ return f(); }} static step h(void) {{ return g(); }}",
    "calls_itself": "static step f(int n) { return n ? f(n - 1) : (step)cut; }",
    "each_calls_the_other": "static step g(int n); static step f(int n) { return n ? g(n) : (step)cut; } static step g(int n) { return f(n - 1); }",
    "no_parameters": f"static step f() {CAST}",
    "name_of_a_member": f"struct s {{ int g; }}; static step f(void) {CAST} int g(struct s *s) {{ return s->g; }}",
}
OVER_LINES = f"""{STEP}static step larger(void)
{{
# 7 "/usr/include/other.h"
    int größe = 1; /* {{ */
#pragma pack(push, 1)
    return größe ? (step)cut : 0;
}} int after(void) {{ return 1; }}
"""
ENUM_THAT_NOBODY_READS = (
    "enum high { H0, H31 = 0x80000000u, H32 = 0x80000001u };\n"
    "static inline int below(enum high h) { __typeof__(h) copy = h; int held[H32 > H0]; return copy > (enum high)-1 && sizeof held; }\n"
)
WITHOUT_A_REFUSAL = f"{STEP}static step f(void) {{ return 0; }}\n"


def result_of(tmp_path, text: str) -> str | ToolProblem:
    return converted(enum_context(tmp_path), text)[0]


def is_refused(result: str | ToolProblem) -> bool:
    return isinstance(result, ToolProblem) and "`(step)cut` makes a pointer to a function of the type step" in result.summary


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("name", KEPT)
def test_a_library_function_that_something_can_run_is_read(tmp_path, name):
    assert is_refused(result_of(tmp_path, IN_A_LIBRARY + STEP + KEPT[name]))


@pytest.mark.usefixtures("needs_clang")
def test_a_name_that_stands_before_every_body_is_a_use(tmp_path):
    assert is_refused(result_of(tmp_path, IN_A_LIBRARY + TABLE_BEFORE_EVERY_BODY))


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("name", LEFT_OUT)
def test_a_static_library_function_that_nothing_runs_is_no_reason_to_refuse(tmp_path, name):
    text = result_of(tmp_path / "library", IN_A_LIBRARY + STEP + LEFT_OUT[name])
    assert isinstance(text, str), text
    assert "(step)cut" not in text and "static int cut(unsigned char x) ;" in text
    assert is_refused(result_of(tmp_path / "project", HEAD + STEP + LEFT_OUT[name]))


@pytest.mark.usefixtures("needs_clang")
def test_a_unit_that_nothing_refuses_keeps_its_text(tmp_path):
    assert result_of(tmp_path, IN_A_LIBRARY + WITHOUT_A_REFUSAL) == IN_A_LIBRARY + WITHOUT_A_REFUSAL


@pytest.mark.usefixtures("needs_clang")
def test_the_lines_and_directives_of_a_body_stay_where_they_are(tmp_path):
    written = IN_A_LIBRARY + OVER_LINES
    text = result_of(tmp_path, written)
    assert [line for line in text.splitlines() if line.startswith("#")] == [line for line in written.splitlines() if line.startswith("#")]
    assert len(text.encode()) == len(written.encode()) and text.count("\n") == written.count("\n")
    assert text.splitlines()[5].strip() == ";" and text.endswith("  int after(void) { return 1; }\n")


@pytest.mark.usefixtures("needs_clang")
def test_the_enum_operands_of_a_library_function_that_nothing_runs_are_not_read(tmp_path):
    assert isinstance(result_of(tmp_path / "unused", IN_A_LIBRARY + ENUM_THAT_NOBODY_READS + "int one(void) { return 1; }"), str)
    assert isinstance(result_of(tmp_path / "used", IN_A_LIBRARY + ENUM_THAT_NOBODY_READS + "int one(void) { return below(H0); }"), ToolProblem)
