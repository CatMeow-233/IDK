from __future__ import annotations

import re

import pytest
from front_end_words_support import (
    cbmc_agrees,
    cbmc_disagrees,
    cbmc_refutes,
    clang_accepts,
    clang_attributes,
    clang_builtin_types,
    clang_keywords,
    clang_on,
    native_value,
)

from leanc.rules.front_end_words import (
    CBMC_COMPUTED_FUNCTIONS,
    CLANG_DROPPED_WORDS,
    DEDUCED_TYPE_WORD,
    DIVERGENT_BUILTIN,
    DIVERGENT_TYPE_WORDS,
    FOLDING_BUILTINS,
    HIDDEN_CALL_ATTRIBUTES,
    MODE_ATTRIBUTES,
    SIGNATURE_WORD,
    TARGET_ATTRIBUTES,
    TYPE_CHANGING_ATTRIBUTES,
    TYPE_SELECTION_WORDS,
)

CLANG_18_KEYWORDS = frozenset(
    "_Alignas _Alignof _Atomic _BitInt _Bool _Complex _Decimal128 _Decimal32 _Decimal64 _ExtInt _Float16 _Generic "
    "_Imaginary _Nonnull _Noreturn _Null_unspecified _Nullable _Nullable_result _Static_assert _Thread_local "
    "__FUNCTION__ __PRETTY_FUNCTION__ __alignof __alignof__ __arm_in __arm_inout __arm_locally_streaming __arm_new "
    "__arm_out __arm_preserves __arm_streaming __arm_streaming_compatible __asm __asm__ __attribute __attribute__ "
    "__auto_type __bf16 __builtin_COLUMN __builtin_FILE __builtin_FILE_NAME __builtin_FUNCTION __builtin_LINE "
    "__builtin_available __builtin_bit_cast __builtin_choose_expr __builtin_convertvector __builtin_offsetof "
    "__builtin_omp_required_simd_align __builtin_types_compatible_p __builtin_va_arg __builtin_vectorelements "
    "__cdecl __complex __complex__ __const __const__ __extension__ __fastcall __float128 __fp16 __func__ __funcref "
    "__ibm128 __imag __imag__ __inline __inline__ __int128 __is_destructible __is_nothrow_destructible __label__ "
    "__module_private__ __objc_no __objc_yes __pascal __private_extern__ __real __real__ __regcall __restrict "
    "__restrict__ __signed __signed__ __stdcall __thiscall __thread __typeof __typeof__ __vectorcall __volatile "
    "__volatile__ asm auto break case char const continue default do double else enum extern float for goto if "
    "inline int long register restrict return short signed sizeof static struct switch typedef typeof union "
    "unsigned void volatile while".split()
)
DROPPED_SHAPES = {
    "specifier": ("static unsigned char slot[3];\nstatic long probe(void) {{ long {word} (slot); return sizeof(slot); }}\n", 8),
    "pointer": ("static unsigned char slot[3];\nstatic long probe(void) {{ char *{word} (slot); return sizeof(slot); }}\n", 8),
    "field": (
        "struct probe_s {{ char a; int {word}; char b; }};\nstatic long probe(void) {{ return sizeof(struct probe_s); }}\n",
        2,
    ),
}
FUNCTION = "{before}\nstatic long probe(void)\n{{\n    {body}\n    return {value};\n}}\n"
GLIBC_TYPES = "#include <stdlib.h>"


def program(value: str, *, before: str = "", body: str = "") -> str:
    return FUNCTION.format(before=before, body=body, value=value)


DIVERGENT_TYPE_PROGRAMS = {
    "_Float16": program("sizeof(+one)", body="_Float16 one = 1;"),
    "_Float32x": program("sizeof(_Float32x)", before=GLIBC_TYPES),
    "_Float64x": program("sizeof(_Float64x)", before=GLIBC_TYPES),
    "__bf16": program("near > one", body="float one = 1; __bf16 rounded = (__bf16)1.001953125f; float near = rounded;"),
}
FLOAT16_VALUES = program("wide + one + one > wide", body="volatile _Float16 wide = 2048, one = 1;")
NARROW_FLOAT = "_Float16"
GNU_MATH = "#define _GNU_SOURCE 1\n#include <math.h>"
FLOAT32X_NAME = program("sizeof(f32xsqrtf64(1.0))", before=GNU_MATH)
FOUR_FLOATS = "typedef float four __attribute__((vector_size(16)));"
BRAIN_FLOAT_BUILTIN = program("sizeof(+__builtin_ia32_cvtne2ps2bf16_128((four){0}, (four){0})[0])", before=FOUR_FLOATS)
FLOAT16_CONSTANT = program("sizeof(+1.0f16)")
NOT_A_TYPE_FOR_CLANG = frozenset({"_Decimal128", "_Decimal32", "_Decimal64", "_Float128x", "__float80"})
MEASURED_BUILTIN_PROGRAMS = {
    "_Generic": program("_Generic((char)0, signed char: 1, default: 2)"),
    "__builtin_types_compatible_p": program("__builtin_types_compatible_p(int (*)(int), int (*)())"),
    "__builtin_classify_type": program("__builtin_classify_type((_Bool)0)"),
    "__builtin_constant_p": program('__builtin_constant_p("abc")'),
    "__builtin_object_size": program("__builtin_object_size(block, 0)", body="char block[7];"),
}
SIGNATURE_PROGRAM = program(f"sizeof({SIGNATURE_WORD})")
DEDUCED_TYPE_PROGRAMS = {
    f"deduced_type_of_{name}": program("sizeof(deduced)", body=f"{DEDUCED_TYPE_WORD} deduced = {initialiser};")
    for name, initialiser in {"string": '"abc"', "name": "__func__", "literal": "(char[3]){1, 2, 3}"}.items()
}
UNBALANCED_LITERAL_PROGRAM = program(
    "9",
    body='int a __attribute__((annotate("))); return 3; int b __attribute__((annotate("))); (void)a;',
)
DIRECTIVE_IN_ATTRIBUTE = "int a __attribute__((unused,\n#{directive}\nunused)); (void)a;"
CLOSES_AN_ATTRIBUTE = ")); return 3; int b __attribute__(("
DIRECTIVE_PROGRAMS = {
    "pragma_in_attribute": program("9", body=DIRECTIVE_IN_ATTRIBUTE.format(directive=f"pragma w {CLOSES_AN_ATTRIBUTE}")),
    "ident_in_attribute": program("9", body=DIRECTIVE_IN_ATTRIBUTE.format(directive=f'ident "{CLOSES_AN_ATTRIBUTE}"')),
    "file_name_in_attribute": program("9", body=DIRECTIVE_IN_ATTRIBUTE.format(directive=f'line 7 "{CLOSES_AN_ATTRIBUTE}"')),
}
RANGE_PROGRAMS = {
    f"range_{name}": program(value, before=before)
    for name, (before, value) in {
        "of_elements": ("static const int slot[4] = {[0 ... 3] = 9};", "slot[2]"),
        "of_an_unsized_array": ("static const int slot[] = {[1 ... 3] = 9};", "sizeof(slot)"),
        "before_a_value": ("static const int slot[4] = {[0 ... 1] = 9, 5};", "slot[2]"),
        "of_records": ("static const struct { int a[3]; } slot[2] = {[0 ... 1].a[1 ... 2] = 9};", "slot[1].a[2]"),
        "in_old_syntax": ("static const int slot[4] = {[0 ... 3] 9};", "slot[2]"),
    }.items()
}
SQUARE = "double a = 0.1; return a * a - 0.010000000000000002 != 0;"
SQUARE_IN_FLOAT = "float a = 0.1f; return a * a != (float)(a * a);"
FUSED = f"{{attribute}} static long square(void) {{{{ {SQUARE} }}}}"
FUSED_TARGET = 'target("fma")'
FUSED_IN_ALL = f"#pragma clang attribute push([[gnu::{FUSED_TARGET}]], apply_to = function)"
PRAGMA_PROGRAMS = {
    "target_for_all_functions": program(
        "square()", before=f"{FUSED_IN_ALL}\n{FUSED.format(attribute='')}\n#pragma clang attribute pop"
    ),
    "evaluation_in_double": program("square()", before=f"static long square(void) {{\n#pragma clang fp eval_method(double)\n{SQUARE_IN_FLOAT} }}"),
    "evaluation_named_by_a_macro": program(
        "square()", before=f"#define contract eval_method\nstatic long square(void) {{\n#pragma clang fp contract(double)\n{SQUARE_IN_FLOAT} }}"
    ),
    "rounding_of_constants": program(
        "third > 0x1.5555555555555p-2", before="#pragma STDC FENV_ROUND FE_UPWARD\nstatic const double third = 1.0 / 3.0;"
    ),
}
AGREED_PROGRAMS = {
    **{
        f"initialiser_{name}": program(value, before=before)
        for name, (before, value) in {
            "goes_back": ("static const int slot[6] = {[4] = 1, [0] = 8, 9, [4] = 7, 6};", "slot[0] * 1000 + slot[1] * 100 + slot[4] * 10 + slot[5]"),
            "of_nested_members": ("static const struct { int a; struct { int b, c[2]; } d; int e; } slot = {.d.c[0] = 5, 6, 7};", "slot.d.c[0] * 100 + slot.d.c[1] * 10 + slot.e"),
            "overrides_a_member": ("static const struct { struct { int a, b; } c; } slot = {.c = {1, 2}, .c.b = 5};", "slot.c.a * 10 + slot.c.b"),
            "in_old_syntax": ("static const struct { int a[3], b; } slot = {b: 7, a: {[1] 5}};", "slot.a[1] * 10 + slot.b"),
            "without_inner_braces": ("static const struct { int a[2], b; } slot[2] = {1, 2, 3, 4, 5};", "slot[0].b * 100 + slot[1].a[0] * 10 + slot[1].a[1]"),
            "from_strings": ('static const char slot[][3] = {"ab", "c", [2] = "def"};', "sizeof(slot) * 1000 + slot[1][0] + slot[1][1] + slot[2][2]"),
            "empty": ("static const struct { int a[2], b; } slot[2] = {{}, {{}, 4}};", "slot[0].b * 10 + slot[1].b"),
            "of_a_flexible_member": ("static struct { int a; int b[]; } slot = {2, {3, 4}};", "slot.b[1]"),
        }.items()
    },
    "case_range": program("seen", body="int seen = 0; for (int i = 0; i < 9; i++) switch (i) { case 2 ... 4: seen += 10; break; default: seen++; }"),
    "contraction_pragma": program("square()", before=f"#pragma STDC FP_CONTRACT ON\n{FUSED.format(attribute='')}"),
    "code_generation_attributes": program("square()", before=FUSED.format(attribute="__attribute__((flatten, minsize, hot))")),
    "vector_size": program("sizeof(quad)", before="typedef float quad __attribute__((vector_size(16)));"),
    "function_name": program("sizeof(__func__) + sizeof(__FUNCTION__)"),
    "float128": program("one + tiny > one", body="volatile __float128 one = 1, tiny = 0x1p-100;"),
    "float32_and_float64": program("sizeof(_Float32) * 10 + sizeof(_Float64)", before=GLIBC_TYPES),
    "choose_expr": program("sizeof(__builtin_choose_expr(1, (char)0, 5L))"),
    "popcountll": program("__builtin_popcountll(0xffull)"),
    "ctzll": program("__builtin_ctzll(8ull)"),
    "balanced_literal": program("3", body='int a __attribute__((deprecated("call w_new() (since 2)"))); (void)a;'),
}
MATRIX = "matrix_type"
MATRIX_OPTION = "-fenable-matrix"
SPECIFIC = "cpu_specific(haswell)"
DISPATCHED = "__attribute__((cpu_dispatch(haswell))) long square(void);"
ATTRIBUTE_PROGRAMS = {
    "target": program("square()", before=FUSED.format(attribute=f"__attribute__(({FUSED_TARGET}))")),
    "target_clones": program("square()", before=f'__attribute__((target_clones("fma", "default"))) long square(void) {{ {SQUARE} }}'),
    **{
        name: program("square()", before=f"__attribute__(({SPECIFIC})) long square(void) {{ {SQUARE} }}\n{DISPATCHED}")
        for name in ("cpu_specific", "cpu_dispatch")
    },
    "address_space": program("sizeof(far_char *)", before="typedef char far_char __attribute__((address_space(270)));"),
    "cleanup": program(
        "seen",
        before="static int seen;\nstatic void mark(int *p)\n{\n    seen = *p;\n}",
        body="{ int held __attribute__((cleanup(mark))) = 7; (void)held; }",
    ),
    "ext_vector_type": program("sizeof(quad)", before="typedef float quad __attribute__((ext_vector_type(4)));"),
    MATRIX: program("sizeof(grid)", before="typedef float grid __attribute__((matrix_type(2, 2)));"),
    "mode": program("sizeof(wide)", before="typedef unsigned wide __attribute__((mode(DI)));"),
    "ms_struct": program(
        "sizeof(struct bits)", before="struct bits { char a : 1; int b : 1; } __attribute__((ms_struct));"
    ),
}
ATTRIBUTE_ARGUMENTS = ("", "(4)", "(16)", "(270)", "(DI)", "(2, 2)", '("x")', "(closed)")
ATTRIBUTE_PROBES = (
    ("typedef unsigned t{index} {attribute};", "100 * sizeof(t{index}) + _Alignof(t{index})"),
    ("", "sizeof(t{index} *)"),
    ("struct b{index} {{ char a : 1; int b : 1; char c; int : 0; char d; }} {attribute};", "sizeof(struct b{index})"),
    ("struct f{index} {{ char a; int b {attribute}; long c; }};", "sizeof(struct f{index})"),
    ("enum e{index} {{ A{index}, B{index} }} {attribute};", "sizeof(enum e{index})"),
)
APPLIED_OR_COMPARED_ELSEWHERE = frozenset({"aligned", "packed", "vector_size"})
_SIZE_REMARK_RE = re.compile(r"^probe\.c:(\d+):\d+: .*result type 'int \(\*\)\[(\d+)\]'", re.MULTILINE)
_ERROR_LINE_RE = re.compile(r"^probe\.c:(\d+):\d+: error: ", re.MULTILINE)
PLAIN_ATTRIBUTE = "unused"


@pytest.mark.usefixtures("needs_clang")
def test_the_keywords_of_the_installed_clang_are_the_measured_ones(tmp_path):
    assert clang_keywords(tmp_path) == CLANG_18_KEYWORDS


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_the_words_clang_drops_and_cbmc_keeps_are_the_listed_ones(tmp_path):
    kept_by_cbmc = set()
    for word in CLANG_18_KEYWORDS:
        for shape, size in DROPPED_SHAPES.values():
            text = shape.format(word=word)
            if clang_accepts(tmp_path, text) and native_value(tmp_path, text) == size and cbmc_refutes(tmp_path, text, size):
                kept_by_cbmc.add(word)
    assert kept_by_cbmc == CLANG_DROPPED_WORDS


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("word", sorted(DIVERGENT_TYPE_PROGRAMS))
def test_cbmc_computes_another_value_with_each_refused_type(tmp_path, word):
    assert cbmc_disagrees(tmp_path, DIVERGENT_TYPE_PROGRAMS[word])


@pytest.mark.usefixtures("needs_clang")
def test_every_refused_type_word_is_measured_or_no_type_for_clang(tmp_path):
    assert set(DIVERGENT_TYPE_PROGRAMS) | NOT_A_TYPE_FOR_CLANG == DIVERGENT_TYPE_WORDS
    for word in NOT_A_TYPE_FOR_CLANG:
        assert clang_on(tmp_path, f"{word} probe;\n", "-fsyntax-only").returncode != 0


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize(
    "text",
    [FLOAT16_VALUES, FLOAT16_CONSTANT, FLOAT32X_NAME, BRAIN_FLOAT_BUILTIN, SIGNATURE_PROGRAM, UNBALANCED_LITERAL_PROGRAM, *DEDUCED_TYPE_PROGRAMS.values(), *DIRECTIVE_PROGRAMS.values(), *RANGE_PROGRAMS.values(), *PRAGMA_PROGRAMS.values(), *MEASURED_BUILTIN_PROGRAMS.values()],
    ids=["float16_values", "float16_constant", "float32x_name", "brain_float_builtin", "signature", "unbalanced_literal", *DEDUCED_TYPE_PROGRAMS, *DIRECTIVE_PROGRAMS, *RANGE_PROGRAMS, *PRAGMA_PROGRAMS, *MEASURED_BUILTIN_PROGRAMS],
)
def test_cbmc_computes_another_value_with_each_refused_construct(tmp_path, text):
    assert cbmc_disagrees(tmp_path, text)


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("suffix", ["f32x", "f64x", "w"])
def test_cbmc_gives_a_constant_only_gcc_reads_another_size(tmp_path, suffix):
    text = program(f"sizeof(1.0{suffix})")
    assert not clang_accepts(tmp_path, text)
    assert cbmc_refutes(tmp_path, text, native_value(tmp_path, text, compiler="gcc"))


def _narrowed(types: str) -> str:
    return types.replace("__bf16", NARROW_FLOAT)


def _result_and_parameters(signature: str) -> tuple[str, str]:
    depth = 0
    for index in range(len(signature) - 1, -1, -1):
        depth += (signature[index] == ")") - (signature[index] == "(")
        if depth == 0:
            return signature[:index], signature[index:]
    raise ValueError(signature)


@pytest.mark.usefixtures("needs_clang")
def test_every_builtin_that_makes_a_narrow_float_without_being_given_one_is_refused(tmp_path):
    split = {name: _result_and_parameters(signature) for name, signature in clang_builtin_types(tmp_path).items()}
    makers = {name for name, (result, given) in split.items() if NARROW_FLOAT in _narrowed(result) and NARROW_FLOAT not in _narrowed(given)}
    assert "__builtin_ia32_cvtne2ps2bf16_128" in makers and "__builtin_huge_valf16" in makers
    assert {name for name in makers if re.fullmatch(DIVERGENT_BUILTIN, name) is None} == set()


COMPUTED_FUNCTIONS = ("__lzcnt", "__lzcnt16", "__lzcnt64", "__popcnt", "__popcnt16", "__popcnt64")


def _with_own_body(function: str) -> str:
    return program(f"{function}(5)", before=f"static int {function}(unsigned x)\n{{\n    return x + 72;\n}}")


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("function", [*COMPUTED_FUNCTIONS, "__builtin_popcount"])
def test_cbmc_ignores_the_body_of_a_function_it_computes_itself(tmp_path, function):
    assert cbmc_disagrees(tmp_path, _with_own_body(function))


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("function", ["popcnt", "__popcnt8", "__lzcnt32", "_popcnt32", "__tzcnt", "_rotl", "_byteswap_ulong"])
def test_cbmc_runs_the_body_of_a_neighbouring_name(tmp_path, function):
    assert cbmc_agrees(tmp_path, _with_own_body(function))


def test_every_type_selection_word_and_folding_builtin_and_computed_function_is_measured():
    assert set(MEASURED_BUILTIN_PROGRAMS) == TYPE_SELECTION_WORDS | FOLDING_BUILTINS
    assert set(COMPUTED_FUNCTIONS) == CBMC_COMPUTED_FUNCTIONS


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("name", sorted(AGREED_PROGRAMS))
def test_cbmc_computes_the_value_of_the_build_for_an_accepted_neighbour(tmp_path, name):
    assert cbmc_agrees(tmp_path, AGREED_PROGRAMS[name])


def _probed_sizes(directory, attributes: list[str]) -> dict[tuple[str, int], int]:
    lines: list[str] = []
    probes: dict[int, tuple[str, int]] = {}
    for index, attribute in enumerate(attributes):
        for probe, (declaration, size) in enumerate(ATTRIBUTE_PROBES):
            lines.append(declaration.format(index=index, attribute=attribute))
            lines.append(f"int (*q{len(lines)}(void))[{size.format(index=index)}] {{ return 1; }}")
            probes[len(lines)] = (attribute, probe)
    text = "\n".join(lines) + "\n"
    remarks = clang_on(directory, text, "-fsyntax-only", "-Wint-conversion", "-fno-caret-diagnostics").stderr
    refused = {int(line) for line in _ERROR_LINE_RE.findall(remarks)}
    return {probes[int(line)]: int(size) for line, size in _SIZE_REMARK_RE.findall(remarks) if int(line) - 1 not in refused}


@pytest.mark.usefixtures("needs_clang")
def test_the_attributes_that_change_a_size_are_the_listed_ones(tmp_path):
    plain = f"__attribute__(({PLAIN_ATTRIBUTE}))"
    spelled = {
        f"__attribute__(({name}{arguments}))": name
        for name in clang_attributes(tmp_path)
        for arguments in ATTRIBUTE_ARGUMENTS
    }
    sizes = _probed_sizes(tmp_path, [plain, *(text for text in spelled if text != plain)])
    assert all((plain, probe) in sizes for probe in range(len(ATTRIBUTE_PROBES)))
    changing = {spelled[text] for (text, probe), size in sizes.items() if size != sizes[(plain, probe)]}
    assert changing == TYPE_CHANGING_ATTRIBUTES - {MATRIX} | MODE_ATTRIBUTES | APPLIED_OR_COMPARED_ELSEWHERE


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("name", sorted(ATTRIBUTE_PROGRAMS))
def test_cbmc_computes_another_value_with_each_refused_attribute(tmp_path, name):
    options = [MATRIX_OPTION] if name == MATRIX else []
    assert cbmc_disagrees(tmp_path, ATTRIBUTE_PROGRAMS[name], *options)


def test_every_refused_attribute_is_measured():
    assert set(ATTRIBUTE_PROGRAMS) == TYPE_CHANGING_ATTRIBUTES | MODE_ATTRIBUTES | HIDDEN_CALL_ATTRIBUTES | TARGET_ATTRIBUTES
