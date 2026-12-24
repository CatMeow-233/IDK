from __future__ import annotations

import pytest

from leanc.rules.constant_sites import (
    ConstantSite,
    SiteScanError,
    array_bound_check,
    checked_constant,
    constant_sites,
    discovered_constant,
    rewritten,
    shown_constant,
    shown_difference,
)

MARKER = '# 1 "src/w.c"\n'
PROJECT_FILES = {"src/w.c": "src/w.c", "include/w.h": "include/w.h"}

OPERANDS = {
    "size_t f(void) { return sizeof(int) + 1; }": ["sizeof(int)"],
    "size_t f(void) { return sizeof(T) * n; }": ["sizeof(T)"],
    "size_t f(void) { return sizeof (n)[p] / 6; }": ["sizeof (n)[p]"],
    "size_t f(void) { return sizeof (x) / sizeof (x)[0]; }": ["sizeof (x)", "sizeof (x)[0]"],
    "size_t f(void) { return sizeof (p)->k.m[2](3)++ - 1; }": ["sizeof (p)->k.m[2](3)++"],
    "size_t f(void) { return sizeof (T){1, 2}.x; }": ["sizeof (T){1, 2}.x"],
    "size_t f(void) { return sizeof *p + 1; }": ["sizeof *p"],
    "size_t f(void) { return sizeof *(p) - 1; }": ["sizeof *(p)"],
    "size_t f(void) { return sizeof *(struct s *)&b[1] - 1; }": ["sizeof *(struct s *)&b[1]"],
    "size_t f(void) { return sizeof -(T)x * 2; }": ["sizeof -(T)x"],
    "size_t f(void) { return sizeof *(T *){0} * 2; }": ["sizeof *(T *){0}"],
    "size_t f(void) { return sizeof ++i, 1; }": ["sizeof ++i"],
    "size_t f(void) { return sizeof &&lab; }": ["sizeof &&lab"],
    "size_t f(void) { return sizeof __extension__ (T)~3 + 1; }": ["sizeof __extension__ (T)~3"],
    'size_t f(void) { return sizeof "a)" "b"[0] + 1; }': ['sizeof "a)" "b"[0]'],
    "size_t f(void) { return sizeof 1.5e+3 + .5; }": ["sizeof 1.5e+3"],
    "size_t f(void) { return sizeof')' + 1; }": ["sizeof')'"],
    "size_t f(void) { return sizeof n<:p:> / 6; }": ["sizeof n<:p:>"],
    "size_t f(void) { return sizeof (T)<%1%>; }": ["sizeof (T)<%1%>"],
    "size_t f(void) { return _Alignof(T) + __alignof__(v) + __alignof v; }": ["_Alignof(T)", "__alignof__(v)", "__alignof v"],
    "size_t f(void) { return __builtin_offsetof(struct s, a[1].b) - 4; }": ["__builtin_offsetof(struct s, a[1].b)"],
    "size_t f(int n) { return __builtin_offsetof(struct { int a[K]; }, a[n]); }": ["__builtin_offsetof(struct { int a[K]; }, a[n])"],
    "size_t f(void) { return sizeof sizeof(int); }": ["sizeof sizeof(int)", "sizeof(int)"],
    "size_t f(void) { return sizeof(char[sizeof(T) * 2]); }": ["sizeof(char[sizeof(T) * 2])", "sizeof(T)"],
    "size_t f(void) { return sizeof(\n#pragma pack(1)\nint) + 1; }": ["sizeof(\n#pragma pack(1)\nint)"],
}
CONDITION = "(n <= sizeof(b) && offsetof_ok)"
FAILURE = '__assert_fail ("n", "src/w.c", 1, __extension__ __PRETTY_FUNCTION__)'
ASSERT_FORMS = {
    "strict mode": f"void f(void) {{ ({CONDITION} ? (void) (0) : {FAILURE}); }}",
    "gnu mode": f"void f(void) {{ ((void) sizeof ({CONDITION} ? 1 : 0), __extension__ ({{ if {CONDITION} ; else {FAILURE}; }})); }}",
}
UNREADABLE = {
    "operand that is no expression": "size_t f(void) { return sizeof ; }",
    "offsetof without a group": "size_t f(void) { return __builtin_offsetof; }",
    "group that does not close": "size_t f(void) { return sizeof(int; }",
    "bracket of another kind": "size_t f(void) { return sizeof(int]); }",
    "end of the text": "size_t n = sizeof",
    "member at the end of the text": "size_t n = sizeof x.",
    "name the check inserts": "static int leanc_constant_0;\nsize_t f(void) { return sizeof(int); }",
}


def _sites(text: str) -> tuple[ConstantSite, ...]:
    return constant_sites(text, PROJECT_FILES.get)


def _brackets(number: int) -> tuple[str, str]:
    return f"<{number}|", f"|{number}>"


@pytest.mark.parametrize("text", OPERANDS)
def test_a_site_covers_its_whole_operand(text):
    marked = MARKER + text
    assert [marked[site.start : site.end] for site in _sites(marked)] == OPERANDS[text]


def test_a_group_read_as_an_expression_is_not_extended_over_an_ambiguous_operator():
    marked = MARKER + "size_t f(void) { return sizeof *(T)-1; }"
    (site,) = _sites(marked)
    assert marked[site.start : site.end] == "sizeof *(T)"


@pytest.mark.parametrize("name", ASSERT_FORMS)
def test_an_assertion_holds_one_copy_of_its_condition_in_both_forms_of_glibc(name):
    marked = MARKER + ASSERT_FORMS[name]
    (site,) = _sites(marked)
    assert marked[site.start :].startswith("sizeof(b) && offsetof_ok)") and marked[site.start - 6 : site.start] == "(n <= "
    assert "sizeof(b)" not in marked[site.end :]


@pytest.mark.parametrize("definition", ["enum { K = 3 }", "enum w_k { K = 3 }", "enum __attribute__((packed)) w_k <% K = 3 %>"])
def test_a_condition_that_defines_an_enumerator_is_refused_where_it_is_written_twice(definition):
    strict, gnu = (MARKER + form.replace("sizeof(b)", f"sizeof({definition})") for form in ASSERT_FORMS.values())
    assert len(_sites(strict)) == 1
    with pytest.raises(SiteScanError, match="defines an enumerator"):
        _sites(gnu)


@pytest.mark.parametrize("use", ["sizeof(enum w_k)", "sizeof((enum w_k)n)", "sizeof(enum w_k (*)(int))"])
def test_a_condition_that_names_an_enumeration_is_read(use):
    assert [len(_sites(MARKER + form.replace("sizeof(b)", use))) for form in ASSERT_FORMS.values()] == [1, 1]


def test_an_assertion_whose_copies_the_enum_conversion_changed_differently_still_holds_one():
    text = MARKER + ASSERT_FORMS["gnu mode"]
    converted = text.replace("sizeof ((", "sizeof (((unsigned)((").replace("offsetof_ok) ?", "offsetof_ok))) ?")
    assert converted != text and len(_sites(converted)) == 3
    (site,) = constant_sites(converted, PROJECT_FILES.get, before_conversion=text)
    assert site.text == "sizeof ( b )" and site.start == converted.rindex("sizeof(b)")


def test_a_conversion_that_adds_a_size_word_is_an_error():
    text = MARKER + "size_t n = sizeof(x);"
    with pytest.raises(SiteScanError, match="other size words"):
        constant_sites(text + "size_t m = sizeof(x);", PROJECT_FILES.get, before_conversion=text)


def test_a_size_cast_to_void_is_a_site_like_the_sizes_inside_it():
    text = "size_t f(void) { (void)sizeof(enum { K = sizeof(T) }); return K; }"
    assert [site.text for site in _sites(MARKER + text)] == ["sizeof ( enum { K = sizeof ( T ) } )", "sizeof ( T )"]


@pytest.mark.parametrize("name", UNREADABLE)
def test_a_text_whose_operands_cannot_be_read_is_an_error(name):
    with pytest.raises(SiteScanError):
        _sites(MARKER + UNREADABLE[name])


def test_a_reserved_name_without_a_site_is_no_error():
    assert _sites(MARKER + "static int leanc_constant_0;") == ()


def test_only_the_lines_of_project_files_are_scanned():
    text = (
        '# 1 "src/w.c"\n#pragma x sizeof(int)\n#include <s.h> /* clang -E -dI */\nchar a[sizeof(int)];\n# 1 "/usr/include/s.h" 1 3\n'
        'char b[sizeof(long)];\n# 9 "include/w.h" 2\n\nchar c[_Alignof(int)];\n'
    )
    assert [(site.text, site.origin.file, site.origin.line) for site in _sites(text)] == [
        ("sizeof ( int )", "src/w.c", 3),
        ("_Alignof ( int )", "include/w.h", 10),
    ]


def test_a_long_operand_is_shown_shortened():
    (site,) = _sites(MARKER + "size_t n = sizeof(" + "x + " * 50 + "x);")
    assert len(site.text) <= 80 and site.show().endswith(" at src/w.c:1")


def test_the_rewriting_nests_and_leaves_the_rest_of_the_text():
    text = MARKER + "char a[sizeof sizeof(int)], b[sizeof(char[sizeof x]) + 1];"
    sites = dict(enumerate(_sites(text)))
    assert rewritten(text, sites, _brackets) == (
        MARKER + "char a[<0|sizeof <1|sizeof(int)|1>|0>], b[<2|sizeof(char[<3|sizeof x|3>])|2> + 1];"
    )
    assert rewritten(text, {}, _brackets) == text


def test_the_inserted_expressions_name_the_site_and_the_value():
    text = "sizeof(int)"
    site = {7: ConstantSite(0, len(text), "sizeof", "", _sites(MARKER + "int a[sizeof x];")[0].origin)}
    assert rewritten(text, site, discovered_constant) == (
        "(sizeof(enum { leanc_constant_7_before = -2, leanc_constant_7 = sizeof(int) }) * 0 + sizeof(struct { _Static_assert(leanc_constant_7 == -1, "
        '"leanc-constant:7"); int m; }) * 0 + leanc_constant_7)'
    )
    assert rewritten(text, site, checked_constant({7: 4})) == (
        "(sizeof(enum { leanc_constant_7 = sizeof(char[sizeof(int) == 4 ? 1 : -1]) }) * 0 + 4)"
    )
    assert rewritten(text, site, array_bound_check({7: 4})) == "(sizeof(char[sizeof(int) == 4 ? 1 : -1]) * 0 + 4)"
    assert rewritten(text, site, shown_constant({7: 4})) == (
        "(sizeof(enum { leanc_constant_7 = sizeof(int), leanc_constant_7_shown = sizeof(char[leanc_constant_7 == 4 ? 1 : "
        f"-{8 << 44} - (long long)leanc_constant_7]) }}) * 0 + 4)"
    )
    assert shown_difference(-(8 << 44) - 24) == (7, 24)
