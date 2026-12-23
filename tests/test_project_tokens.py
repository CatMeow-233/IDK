from __future__ import annotations

import time

import pytest

from leanc.rules.number_literals import canonical_number
from leanc.rules.project_tokens import (
    END_OF_DIRECTIVE,
    END_OF_TEXT,
    TokenDifference,
    first_difference,
    inline_bodies_clang_may_omit,
    project_tokens,
    tag_defined_twice,
    with_iso_asserts,
)

PROJECT_FILES = {"a.c": "a.c", "include/a.h": "include/a.h"}
MARKER = '# 1 "a.c"\n'
SECONDS_FOR_HOSTILE_TEXT = 20.0
HOSTILE_REPEATS = 20000
FAILURE = '__assert_fail ("n > 0", "a.c", {line}, __extension__ __PRETTY_FUNCTION__)'


def _tokens(text: str, *, marker: str = MARKER):
    return project_tokens(marker + text, PROJECT_FILES.get)


def _difference(clang: str, verifier: str) -> TokenDifference | None:
    return first_difference(_tokens(clang), _tokens(verifier))


def _strict_assert(condition: str = "n > 0", line: int = 3) -> str:
    return f"(({condition}) ? (void) (0) : {FAILURE.format(line=line)});"


def _gnu_assert(condition: str = "n > 0", checked: str | None = None, line: int = 4) -> str:
    return (
        f"((void) sizeof (({condition}) ? 1 : 0), __extension__ ({{ if ({checked or condition}) ; else "
        f"{FAILURE.format(line=line)}; }}));"
    )


SAME_PROGRAM = {
    "blanks and line breaks": ("int  a;\nint b;", "int a; int\tb;"),
    "diagnostic pragmas": ('#pragma clang diagnostic push\n#pragma GCC diagnostic ignored "-Wx"\nint a;', "int a;"),
    "hexadecimal and decimal int": ("x = 2147483647;", "x = 0x7fffffff;"),
    "hexadecimal and decimal long": ("x = 9223372036854775807L;", "x = 0x7fffffffffffffffL;"),
    "suffix case": ("x = 1ul;", "x = 1UL;"),
    "octal": ("x = 017;", "x = 15;"),
    "DBL_MAX": ("d = 1.7976931348623157e+308;", "d = ((double)1.79769313486231570814527423731704357e+308L);"),
    "DBL_MIN": ("d = 2.2250738585072014e-308;", "d = ((double)2.22507385850720138309023271733240406e-308L);"),
    "DBL_TRUE_MIN": ("d = 4.9406564584124654e-324;", "d = ((double)4.94065645841246544176568792868221372e-324L);"),
    "FLT_MAX": ("f = 3.40282347e+38F;", "f = 3.40282346638528859811704183484516925e+38F;"),
    "strict and gnu assert": (_strict_assert(), _gnu_assert()),
    "assert line of a call on two lines": (_gnu_assert(line=3), _gnu_assert(line=4)),
    "assert text a macro expanded": (_strict_assert(), _gnu_assert().replace('"n > 0"', '"n > 0x0"')),
    "assert in an assert": (_strict_assert(f"f({_strict_assert()[:-1]}, 1)"), _gnu_assert(f"f({_gnu_assert()[:-1]}, 1)")),
}

OTHER_PROGRAM = {
    "value": ("x = 9;", "x = 3;"),
    "unsigned int against long": ("x = 4294967295;", "x = 0xffffffff;"),
    "int against long": ("x = 1;", "x = 1L;"),
    "long against long long": ("x = 1L;", "x = 1LL;"),
    "float against double": ("d = 1.5F;", "d = 1.5;"),
    "long double against double": ("d = 1.5L;", "d = 1.5;"),
    "neighbouring doubles": ("d = 0.1;", "d = 0.10000000000000002;"),
    "narrowed long double that is no limit of gcc": ("d = 1.5;", "d = ((double)1.5L);"),
    "long double in a longer expression": ("d = 1.5 x);", "d = ((double)1.5L * x);"),
    "assert condition": (_strict_assert(), _gnu_assert("n > 1")),
    "assert whose two conditions differ": (_strict_assert(), _gnu_assert("n > 0", "n > 1")),
    "own assert failure function": (
        "void __assert_fail(int line);" + _strict_assert(),
        "void __assert_fail(int line);" + _gnu_assert(),
    ),
    "operator split": ("a ++b;", "a + +b;"),
    "comment opened by two operators": ("a = b / *p;", "a = b /*p;"),
    "blanks in a string": ('s = "a  b";', 's = "a b";'),
    "trigraph read as an escape": (r's = "a\0";', 's = "a??/0";'),
    "string prefix": ('s = L "a";', 's = L"a";'),
    "identifier with a non-ASCII letter": ("int a\u00e9;", "int a \u00e9;"),
    "non-ASCII blank": ("int a\u00a0b;", "int a b;"),
    "directive against code after it": ("#pragma pack(1)\nint a;", "#pragma pack(1) int a;"),
    "pragma that only names a diagnostic": ("int a;", "#pragma omp clang diagnostic\nint a;"),
    "diagnostic pragma the preprocessor did not write": ("int a;", " # pragma clang diagnostic push\nint a;"),
    "nothing where a pragma stands": ("int a;", "#pragma pack(1)\nint a;"),
    "text after an unclosed quote": ("x(' a\n) b;", "x(' a ) b;"),
    "raw string": ('s = R"(a)";', 's = R"(a)";'),
    "end of the text": ("int a;", "int a; int b;"),
}


@pytest.mark.parametrize("clang, verifier", SAME_PROGRAM.values(), ids=SAME_PROGRAM)
def test_spellings_of_one_program_do_not_differ(clang, verifier):
    assert _difference(clang, verifier) is None


@pytest.mark.parametrize("clang, verifier", OTHER_PROGRAM.values(), ids=OTHER_PROGRAM)
def test_another_program_differs_in_both_directions(clang, verifier):
    assert _difference(clang, verifier) is not None
    assert _difference(verifier, clang) is not None


def test_the_first_difference_names_the_place_and_both_texts():
    found = _difference("int a;\nx = 9;", "int a;\nx = 3;")
    assert found is not None
    assert (found.origin.file, found.origin.line) == ("a.c", 2)
    assert (found.by_clang, found.by_verifier) == ("9 ;", "3 ;")
    longer = _difference("int a;", "int a; int b;")
    assert longer is not None and longer.by_clang == END_OF_TEXT


def test_only_text_of_project_files_is_read_whatever_the_marker_flags_say():
    text = '# 1 "/usr/include/x.h" 1 3 4\nint system;\n# 1 "include/a.h" 1 3\nint header;\n# 2 "a.c" 2\nint own;\n'
    tokens = _tokens(text)
    assert [token.text for token in tokens] == ["int", "header", ";", "int", "own", ";"]
    assert (tokens[0].origin.file, tokens[0].origin.line) == ("include/a.h", 1)
    assert (tokens[-1].origin.file, tokens[-1].origin.line) == ("a.c", 2)


def test_text_without_a_marker_is_read():
    assert [token.text for token in _tokens("int a;", marker="")] == ["int", "a", ";"]


def test_a_marker_shaped_line_with_more_text_is_no_marker():
    tokens = _tokens('# 1 "/usr/include/x.h" int hidden;\nint own;')
    assert [token.text for token in tokens][-4:] == [END_OF_DIRECTIVE, "int", "own", ";"]


def test_an_assert_is_written_in_the_iso_form_and_the_rest_of_the_text_is_kept():
    respelled = '(({}) ? (void) (0) : __assert_fail ("", "", 0, __extension__ __PRETTY_FUNCTION__));'
    for spelled in (_strict_assert, _gnu_assert):
        nested = spelled(f"f({spelled()[:-1]},\n 1)")
        text = f"{MARKER}int a; /**/ {nested} s = \"x  y\";\n"
        inner = respelled.format("n > 0")[:-1]
        result = with_iso_asserts(text, PROJECT_FILES.get)
        assert result.startswith(f"{MARKER}int a; /**/ (") and result.endswith(' s = "x  y";\n')
        assert result.replace(" ", "") == text.replace(nested, respelled.format(f"f({inner},\n 1)")).replace(" ", "")


@pytest.mark.parametrize("text", ["void __assert_fail(int line);" + _gnu_assert(), "int a;"], ids=["own function", "no assert"])
def test_a_text_without_a_glibc_assert_is_not_changed(text):
    assert with_iso_asserts(text, lambda file: file) == text


@pytest.mark.parametrize(
    "literal",
    ["08", "09u", "1" * 5000, "0x" + "f" * 5000, "0" * 5000, "1e2000000", "1e-2000000", "1" * 5000 + ".5", "0x1p99999999",
     "1e" + "9" * 5000, "1e400", "1e-400", "0b101", "0x1.8p1", "1.0L", "1.0q", "0x1g", "18446744073709551616", "1'000"],
)
def test_a_number_the_rules_do_not_cover_keeps_its_spelling(literal):
    started = time.process_time()
    assert canonical_number(literal) == literal
    assert time.process_time() - started < SECONDS_FOR_HOSTILE_TEXT


@pytest.mark.parametrize(
    "hostile",
    ["(" * HOSTILE_REPEATS, ")" * HOSTILE_REPEATS, "__assert_fail(" * HOSTILE_REPEATS, '"' * (HOSTILE_REPEATS + 1),
     "'\\" * HOSTILE_REPEATS, "((double)" * HOSTILE_REPEATS, "1.5e300 " * HOSTILE_REPEATS, "." * HOSTILE_REPEATS],
    ids=["open", "close", "assert", "quotes", "escapes", "casts", "floats", "dots"],
)
def test_hostile_text_is_compared_in_bounded_time(hostile):
    started = time.process_time()
    assert _difference(hostile + " a", hostile + " b") is not None
    assert time.process_time() - started < SECONDS_FOR_HOSTILE_TEXT


STATIC_INLINES = (
    "static inline int f(void);",
    "inline static int f(void);",
    "static __inline__ int f(void);",
    "static __attribute__((always_inline)) inline int f(void) { return 1; }",
    "int f(void);",
)
EXTERNAL_INLINES = (
    "inline int f(void);",
    "extern __inline __attribute__((__gnu_inline__)) int f(void);",
    "inline int f(void) { static int calls; return ++calls; }",
    "inline int f(int a[static 3]);",
    "static int g; __inline__ int f(void);",
    "static int g(void) { return 1; } inline int f(void);",
    "#pragma static\ninline int f(void);",
    "inline\n#pragma static\nint f(void);",
    "inline",
)
GLIBC_INLINE = "extern __inline __attribute__ ((__gnu_inline__)) int __attribute__ ((__nothrow__)) w_get (int size) { return size; }"
PLAIN_INLINE = GLIBC_INLINE.replace("extern ", "")
INLINES_WITH_A_NAME_NOT_READ = (
    "extern __inline w_type (*w_get(void))(int) { return 0; }",
    "extern __inline w_type (w_get)(void) { return 0; }",
    "extern __inline __typeof__(int) (w_get)(void) { return 0; }",
)


@pytest.mark.parametrize("text", STATIC_INLINES)
def test_a_static_inline_function_hides_no_body(text):
    assert not inline_bodies_clang_may_omit(_tokens(text), _tokens(text))


@pytest.mark.parametrize("text", EXTERNAL_INLINES)
def test_an_inline_function_of_the_project_that_is_not_static_may_hide_its_body(text):
    assert inline_bodies_clang_may_omit(_tokens(text), _tokens(text))


@pytest.mark.parametrize(
    "outside, project, omitted",
    [
        (GLIBC_INLINE, "int size;", False),
        (GLIBC_INLINE, "int f(void) { return w_get(1); }", True),
        (GLIBC_INLINE + " static __inline int g(void) { return w_get(1); }", "int f(void);", True),
        ("extern int w_get (int size); struct s { int size; };" + GLIBC_INLINE, "int f(void);", False),
        (GLIBC_INLINE + GLIBC_INLINE.replace("w_get", "w_put").replace("return size", "return w_get(size)"), "int f(void);", False),
        (GLIBC_INLINE + GLIBC_INLINE.replace("w_get", "w_put").replace("return size", "return w_get(size)"), "int g = w_put(1);", True),
        (PLAIN_INLINE, "int f(void);", True),
        *((outside, "int f(void);", True) for outside in INLINES_WITH_A_NAME_NOT_READ),
        ("extern __inline __typeof__(int) w_get(void) { return 1; }", "int f(void);", False),
    ],
)
def test_an_outside_inline_function_may_hide_its_body_where_the_unit_uses_it(outside, project, omitted):
    assert inline_bodies_clang_may_omit(_tokens(project), _tokens(f"{outside}\n{project}")) is omitted


ONE_DEFINITION_FOR_EACH_TAG = (
    "struct t; struct t { int a; }; struct t f(struct t x);",
    "enum { A }; enum { B }; struct { struct { int x; } y; } z;",
    "struct s { int a; }; struct t { struct s *p; } __attribute__((packed));",
    'const char *s = "struct t {"; struct t { int a; };',
    "union __attribute__((aligned(8))) t { int a; }; union __attribute__((aligned(8))) t x;",
)
TWO_DEFINITIONS_OF_ONE_TAG = (
    "struct t { int a; }; void f(void) { struct t { char a; } x; }",
    "enum t { A }; void f(void) { enum __attribute__((packed)) __attribute((aligned(8))) t { B }; }",
    "void f(void) { struct t { int a; } x; } void g(void) { union t <% int a; %> x; }",
    '# 1 "outside.h" 3\nstruct t { int a; };\n# 2 "a.c" 2\nvoid f(void) { struct\n# 1 "include/a.h" 1\nt { char a; } x; }',
)


@pytest.mark.parametrize("text", ONE_DEFINITION_FOR_EACH_TAG)
def test_a_tag_with_one_definition_is_no_finding(text):
    assert tag_defined_twice(project_tokens(MARKER + text, str)) is None


@pytest.mark.parametrize("text", TWO_DEFINITIONS_OF_ONE_TAG)
def test_a_second_definition_of_a_tag_is_found(text):
    assert tag_defined_twice(project_tokens(MARKER + text, str)).text == "t"


@pytest.mark.parametrize("cut", ["struct", "struct __attribute__", "enum __attribute__((", "union __attribute__((packed)) t"])
def test_a_text_that_ends_inside_a_definition_defines_no_tag(cut):
    assert tag_defined_twice(project_tokens(MARKER + cut, str)) is None
