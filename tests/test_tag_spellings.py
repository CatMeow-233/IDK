from __future__ import annotations

import pytest

from leanc.rules.tag_spellings import spelled_tags

SPELLINGS = {
    "definition": ("struct w_frame { int a; };", {("struct", "w_frame")}),
    "union and enum": ("union w_u { int a; }; enum w_e { W_A };", {("union", "w_u"), ("enum", "w_e")}),
    "use without a definition": ("extern struct w_frame *w_p;", {("struct", "w_frame")}),
    "tag on the next line": ("struct\n  w_frame *w_p;", {("struct", "w_frame")}),
    "line marker between keyword and tag": ('struct\n# 5 "w.h"\nw_frame *w_p;', {("struct", "w_frame")}),
    "gnu attribute before the tag": (
        "struct __attribute__((__packed__, __aligned__(8))) w_frame { int a; };",
        {("struct", "__attribute__"), ("struct", "w_frame")},
    ),
    "standard attribute before the tag": ("union [[gnu::packed]] w_u { int a; };", {("union", "w_u")}),
    "declarator in parentheses after the tag": ("struct w_frame (*w_make)(void);", {("struct", "w_frame")}),
    "unnamed record": ("typedef _Atomic struct { _Bool v; } atomic_flag;", set()),
    "word that only starts like a keyword": ("int structure; struct_t w_v;", set()),
    "string literal": ('const char *w_text = "struct atomic_flag";', set()),
    "character literals around a quote": ("char w_q = '\"'; struct w_frame *w_p; char w_r = '\"';", {("struct", "w_frame")}),
    "escaped quote in a string": ('const char *w_text = "a \\" struct w_in"; struct w_out *w_p;', {("struct", "w_out")}),
    "pragma line": ("#pragma weak struct w_in\nstruct w_out *w_p;", {("struct", "w_out")}),
    "keyword at the end": ("struct", set()),
    "unclosed attribute": ("struct __attribute__((", {("struct", "__attribute__")}),
}


@pytest.mark.parametrize("name", SPELLINGS)
def test_tags_are_the_words_a_record_keyword_introduces(name):
    text, expected = SPELLINGS[name]
    assert spelled_tags(text) == expected
