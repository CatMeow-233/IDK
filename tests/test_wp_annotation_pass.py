from __future__ import annotations

from pathlib import Path

import pytest

from leanc.backends.wp import run_wp
from leanc.backends.wp.annotation_pass import (
    ANNOTATION_MARK,
    ANNOTATION_PASS_CONSEQUENCE,
    annotation_pass_problem,
    annotation_spans,
    code_lines,
    kept_annotation_pass,
)
from leanc.foundation.status import Outcome
from leanc.specs.model import Spec
from leanc.toolchain.context import BackendContext, make_context

PREPROCESSED = (
    "#define K 3\n"
    "/*@ requires x > K;\n"
    "    ensures \\result == x + 1; */\n"
    "int f(int x) { int y = x; /*@ assert y > K; */ y = y + 1; //@ assert y > K;\n"
    "  /*@ assert y > 0;\n"
    "      */ return y; }\n"
    "//@ ghost int g = K;\n"
    "int h(void) { return /*@ ghost 1 + */ 0; }\n"
)
PARSED = (
    "\n"
    "/*@ requires x > 3;\n"
    "    ensures \\result == x + 1;*/\n"
    "int f(int x) { int y = x; /*@ assert y > 3;*/ y = y + 1; /*@ assert y > 3;*/\n"
    "  /*@ assert y > 0;\n"
    "*/ return y; }\n"
    "/*@ ghost int g = 3;*/\n"
    "int h(void) { return /*@ ghost 1 +*/ 0; }\n"
)
JOINED_STATEMENT = "    if (a > 999) b = 0;"
HIDDEN_PREPROCESSED = f"int add(int a, int b)\n{{\n#define HIDE_NEXT \\\n{JOINED_STATEMENT}\n    return a + b;\n}}\n"
HIDDEN_PARSED = "int add(int a, int b)\n{\n\n\n    return a + b;\n}\n"
PRAGMA_PREPROCESSED = "#pragma note #define ensures ensures \\true ||\nint x;\n"
PRAGMA_PARSED = "#pragma note \nint x;\n"
LITERAL_LINES = 'char *s = "/*@ not an annotation */"; char q = \'"\'; /*@{ group */ int z;\n'
ADD_H = """\
#ifndef ADD_H
#define ADD_H
/*@ requires -1000 <= a <= 1000 && -1000 <= b <= 1000;
    assigns \\nothing;
    ensures \\result == a + b; */
int add(int a, int b);
#endif
"""
HIDING_ADD_C = '#include "add.h"\n\nint add(int a, int b)\n{\n#define HIDE_NEXT \\/**/\n' + JOINED_STATEMENT + "\n    return a + b;\n}\n"
PLAIN_ADD_C = '#include "add.h"\n\nint add(int a, int b)\n{\n    return a + b;\n}\n'
QUOTE_ADD_C = (
    '#include "add.h"\n\nint add(int a, int b)\n{\n    int k = b;\n#define k (k ^ (a > 999))\n'
    "    //@ assert 1 == 1 # it's\n    ; //*/\n    return a + k; // '\n#undef k\n}\n"
)


def test_code_lines_keep_code_and_mark_each_annotation():
    lines = code_lines(PREPROCESSED, macro_lines=True).lines
    assert lines[0] == "" and lines[1] == ANNOTATION_MARK and lines[2] == ""
    assert lines[3] == ANNOTATION_MARK.join(["int f(int x) { int y = x;", "y = y + 1;", ""])
    assert lines[5] == "return y; }" and lines[7] == ANNOTATION_MARK.join(["int h(void) { return", "0; }"])


def test_literals_and_doxygen_groups_are_code():
    assert code_lines(LITERAL_LINES, macro_lines=True).lines[0] == LITERAL_LINES.rstrip("\n")


def test_the_text_frama_c_writes_for_annotations_and_macros_is_the_same_code():
    assert annotation_pass_problem("src/a.c", PREPROCESSED, PARSED) is None


def test_a_parsed_text_that_ends_early_is_reported():
    kept = PARSED[: PARSED.index("\n  /*@ assert y > 0;")]
    problem = annotation_pass_problem("src/a.c", PREPROCESSED, kept)
    assert "kept 4 of " in problem and ANNOTATION_PASS_CONSEQUENCE in problem


def test_a_statement_frama_c_joins_into_a_macro_is_reported():
    problem = annotation_pass_problem("src/a.c", HIDDEN_PREPROCESSED, HIDDEN_PARSED)
    assert problem is not None and ANNOTATION_PASS_CONSEQUENCE in problem
    assert f"line 4 of its preprocessed text (preprocessed: {JOINED_STATEMENT.strip()!r}; parsed: '')" in problem


def test_a_define_frama_c_finds_inside_a_line_is_reported():
    problem = annotation_pass_problem("src/a.c", PRAGMA_PREPROCESSED, PRAGMA_PARSED)
    assert problem is not None and "line 1 of its preprocessed text" in problem


QUOTED_LINE_ANNOTATION = "  //@ assert 1 == 1 # it's\n  ; //*/\n  *out = arr[(k ^ (len > 9))]; // '\n"
QUOTED_LINE_ANNOTATION_PARSED = "  /*@ assert 1 == 1 # it's\n  ; //*/\n  *out = arr[((k ^ (len > 9)) ^ (len > 9))]; // '*/\n"
BROKEN_PRAGMA = "#pragma note don't\nint x;\n"


def test_code_an_open_quote_pulls_into_a_line_annotation_is_reported():
    problem = annotation_pass_problem("src/a.c", QUOTED_LINE_ANNOTATION, QUOTED_LINE_ANNOTATION_PARSED)
    assert problem is not None and "changed line 2 of its preprocessed text (preprocessed: '; //*/'; parsed: '')" in problem


def test_a_literal_that_does_not_end_on_its_line_is_reported():
    problem = annotation_pass_problem("src/a.c", BROKEN_PRAGMA, BROKEN_PRAGMA)
    assert problem is not None and "line 1 of Frama-C's preprocessed text of src/a.c has a string or character literal" in problem


def test_code_behind_a_comment_that_frama_c_leaves_open_is_reported():
    parsed = "int f(int a) {\n    int x = 0;\n    /*@*/ x = a; /* */ return x; }\n"
    for preprocessed in (parsed, parsed.replace("/*@*/", "/*@ */")):
        problem = annotation_pass_problem("src/a.c", preprocessed, parsed)
        assert problem is not None and "line 3 of the text Frama-C parses of src/a.c holds /*@*/" in problem


def test_a_slash_behind_the_start_of_a_comment_does_not_end_it():
    text = "int a; /*/ int b; //@ int c; */ int d;\n"
    assert code_lines(text, macro_lines=True).lines[0] == text.rstrip("\n")
    assert annotation_spans(text, macro_lines=True) == []


def test_ghost_code_ends_at_the_comment_close_outside_its_literals():
    text = '/*@ ghost char *g = "*/"; */ int x;\n'
    assert code_lines(text, macro_lines=False).lines[0] == ANNOTATION_MARK.join(["", "int x;"])


def test_a_missing_or_ambiguous_annotation_pass_text_is_an_error(tmp_path):
    kept = tmp_path / "a.c1234.i"
    kept.write_text(PREPROCESSED)
    assert kept_annotation_pass(kept) is None
    assert ANNOTATION_PASS_CONSEQUENCE in annotation_pass_problem("src/a.c", PREPROCESSED, None)
    (tmp_path / "a.c1234.i5678.pp").write_text(PARSED)
    assert kept_annotation_pass(kept) == PARSED
    (tmp_path / "a.c1234.i9999.pp").write_text(PARSED)
    assert kept_annotation_pass(kept) is None


def _project(tmp_path: Path, source: str) -> BackendContext:
    root = tmp_path / "proj"
    for rel, text in {"include/add.h": ADD_H, "src/impl.c": source}.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    spec = Spec.model_validate({
        "spec_id": "wp-annotation-pass",
        "version": 1,
        "title": "wp annotation pass",
        "requirement": "test",
        "target": {"function": "add", "signature": "int add(int a, int b)", "returns": {"type": "int"}},
        "sources": {"editable": ["src/impl.c"], "headers": ["include/add.h"], "include_dirs": ["include"]},
        "wp": {"provers": ["alt-ergo"], "prover_timeout_s": 2, "timeout_s": 120},
        "gates": ["compile", "wp"],
    })
    return make_context(spec, root, root / ".leanc" / "runs" / "r1")


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_code_frama_c_hides_in_a_macro_is_an_error(tmp_path):
    result = run_wp(_project(tmp_path, HIDING_ADD_C))
    assert result.outcome is Outcome.ERROR, result.summary
    assert ANNOTATION_PASS_CONSEQUENCE in result.summary and JOINED_STATEMENT.strip() in result.summary
    assert [found.rule_id for found in result.diagnostics] == ["annotation-pass"]


@pytest.mark.usefixtures("needs_framac", "needs_clang")
@pytest.mark.parametrize("comment", ["/*@*/", "/*@ */", "//@\n"])
def test_code_frama_c_skips_behind_an_empty_annotation_is_an_error(tmp_path, comment):
    source = PLAIN_ADD_C.replace("    return a + b;", f"    int sum = a + b;\n    {comment} sum = a; /* */\n    return sum;")
    result = run_wp(_project(tmp_path, source))
    assert result.outcome is Outcome.ERROR, result.summary
    assert "skips the code up to the next */" in result.summary


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_plain_code_passes_the_annotation_pass_comparison(tmp_path):
    result = run_wp(_project(tmp_path, PLAIN_ADD_C))
    assert result.outcome is Outcome.PASS, result.summary


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_code_frama_c_pulls_into_a_line_annotation_is_an_error(tmp_path):
    result = run_wp(_project(tmp_path, QUOTE_ADD_C))
    assert result.outcome is Outcome.ERROR, result.summary
    assert ANNOTATION_PASS_CONSEQUENCE in result.summary
