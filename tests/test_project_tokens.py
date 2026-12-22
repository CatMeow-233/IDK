from __future__ import annotations

import time

import pytest

from leanc.rules.number_literals import canonical_number, double_of_long_double
from leanc.rules.project_tokens import (
    END_OF_DIRECTIVE,
    END_OF_TEXT,
    TokenDifference,
    first_difference,
    names_external_inline,
    project_tokens,
)

PROJECT_FILES = {"a.c": "a.c", "include/a.h": "include/a.h"}
MARKER = '# 1 "a.c"\n'
TRACED_INCLUDE = "#include <stdio.h> /* clang -E -dI */\n"
SECONDS_FOR_HOSTILE_TEXT = 20.0
HOSTILE_REPEATS = 20000
ABOVE_HALF = "1.0000000000000001110231494954629083427022351315827108919620513916015625"
FAILURE = '__assert_fail ("n > 0", "a.c", {line}, __extension__ __PRETTY_FUNCTION__)'


def _tokens(text: str, *, marker: str = MARKER, directive_lines: bool = False):
    return project_tokens(marker + text, PROJECT_FILES.get, directive_lines=directive_lines)


def _difference(clang: str, verifier: str) -> TokenDifference | None:
    return first_difference(_tokens(clang, directive_lines=True), _tokens(verifier))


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
    "long double rounded twice": (
        "d = 1.0000000000000002;",
        "d = ((double)1.00000000000000011102230246251565404236316680908203126L);",
    ),
    "long double only x87 rounds down": ("d = 1.0;", f"d = ((double){ABOVE_HALF}L);"),
    "long double only binary128 rounds up": ("d = 1.0000000000000002;", f"d = ((double){ABOVE_HALF}L);"),
    "long double in a longer expression": ("d = 1.5 x);", "d = ((double)1.5L * x);"),
    "assert condition": (_strict_assert(), _gnu_assert("n > 1")),
    "assert whose two conditions differ": (_strict_assert(), _gnu_assert("n > 0", "n > 1")),
    "assert text": (_strict_assert(), _gnu_assert().replace('"n > 0"', '"n > 1"')),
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


def test_only_the_clang_trace_drops_its_include_lines():
    assert _tokens(TRACED_INCLUDE, directive_lines=True) == []
    assert _tokens(TRACED_INCLUDE) != []


@pytest.mark.parametrize(
    "literal",
    ["08", "09u", "1" * 5000, "0x" + "f" * 5000, "0" * 5000, "1e2000000", "1e-2000000", "1" * 5000 + ".5", "0x1p99999999",
     "1e" + "9" * 5000, "1e400", "1e-400", "0b101", "0x1.8p1", "1.0L", "1.0q", "0x1g", "18446744073709551616", "1'000"],
)
def test_a_number_the_rules_do_not_cover_keeps_its_spelling(literal):
    started = time.monotonic()
    assert canonical_number(literal) == literal
    assert double_of_long_double(literal + "L") is None
    assert time.monotonic() - started < SECONDS_FOR_HOSTILE_TEXT


@pytest.mark.parametrize(
    "hostile",
    ["(" * HOSTILE_REPEATS, ")" * HOSTILE_REPEATS, "__assert_fail(" * HOSTILE_REPEATS, '"' * (HOSTILE_REPEATS + 1),
     "'\\" * HOSTILE_REPEATS, "((double)" * HOSTILE_REPEATS, "1.5e300 " * HOSTILE_REPEATS, "." * HOSTILE_REPEATS],
    ids=["open", "close", "assert", "quotes", "escapes", "casts", "floats", "dots"],
)
def test_hostile_text_is_compared_in_bounded_time(hostile):
    started = time.monotonic()
    assert _difference(hostile + " a", hostile + " b") is not None
    assert time.monotonic() - started < SECONDS_FOR_HOSTILE_TEXT


@pytest.mark.parametrize(
    "text, external",
    [
        ("static inline int f(void);", False),
        ("inline static int f(void);", False),
        ("static __inline__ int f(void);", False),
        ("inline int f(void);", True),
        ("extern __inline __attribute__((__gnu_inline__)) int f(void);", True),
        ("static int g; __inline__ int f(void);", True),
        ("inline", True),
        ("int f(void);", False),
    ],
)
def test_an_inline_function_that_is_not_static_is_noticed(text, external):
    assert names_external_inline(_tokens(text)) is external
