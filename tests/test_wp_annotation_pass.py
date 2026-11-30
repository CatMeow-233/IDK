from __future__ import annotations

from pathlib import Path

import pytest

from leanc.backends.wp import run_wp
from leanc.backends.wp.annotation_pass import (
    ANNOTATION_MARK,
    ANNOTATION_PASS_CONSEQUENCE,
    annotation_pass_problem,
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


def test_code_lines_keep_code_and_mark_each_annotation():
    lines = code_lines(PREPROCESSED, macro_lines=True)
    assert lines[0] == "" and lines[1] == ANNOTATION_MARK and lines[2] == ""
    assert lines[3] == ANNOTATION_MARK.join(["int f(int x) { int y = x;", "y = y + 1;", ""])
    assert lines[5] == "return y; }" and lines[7] == ANNOTATION_MARK.join(["int h(void) { return", "0; }"])


def test_literals_and_doxygen_groups_are_code():
    assert code_lines(LITERAL_LINES, macro_lines=True)[0] == LITERAL_LINES.rstrip("\n")


def test_the_text_frama_c_writes_for_annotations_and_macros_is_the_same_code():
    assert annotation_pass_problem("src/a.c", PREPROCESSED, PARSED) is None


def test_a_statement_frama_c_joins_into_a_macro_is_reported():
    problem = annotation_pass_problem("src/a.c", HIDDEN_PREPROCESSED, HIDDEN_PARSED)
    assert problem is not None and ANNOTATION_PASS_CONSEQUENCE in problem
    assert f"line 4 of its preprocessed text (preprocessed: {JOINED_STATEMENT.strip()!r}; parsed: '')" in problem


def test_a_define_frama_c_finds_inside_a_line_is_reported():
    problem = annotation_pass_problem("src/a.c", PRAGMA_PREPROCESSED, PRAGMA_PARSED)
    assert problem is not None and "line 1 of its preprocessed text" in problem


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


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_plain_code_passes_the_annotation_pass_comparison(tmp_path):
    result = run_wp(_project(tmp_path, PLAIN_ADD_C))
    assert result.outcome is Outcome.PASS, result.summary
