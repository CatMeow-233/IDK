from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from leanc.backends.cbmc.entered_files import (
    ALIASED_ENTRY_CONSEQUENCE,
    IncludeComparison,
    Verifier,
    compare_includes,
    entered_files_summary,
    include_trace_argv,
)
from leanc.rules.include_trace import (
    DIRECTIVE_TRACE_SUFFIX,
    MAIN_FILE,
    TracedDirective,
    TracedSpan,
    enters_alias,
    include_trace,
)

SOURCE = "src/impl.c"
CONSEQUENCE = "no verdict"
TRACE = DIRECTIVE_TRACE_SUFFIX
CLANG_TEXT = "\n".join([
    '# 1 "src/impl.c"',
    '# 1 "<built-in>" 1',
    '# 1 "<built-in>" 3',
    '# 1 "<command line>" 1',
    '# 1 "<built-in>" 2',
    f'#include "forced.h"{TRACE}',
    '# 1 "<built-in>"',
    '# 1 "include/forced.h" 1',
    '# 2 "<built-in>" 2',
    '# 1 "src/impl.c" 2',
    f'#include "a.h"{TRACE}',
    '# 1 "src/impl.c"',
    '# 1 "include/a.h" 1',
    f'#include <stdint.h>{TRACE}',
    '# 2 "include/a.h"',
    '# 1 "/usr/include/stdint.h" 1 3 4',
    "typedef int i;",
    '# 3 "include/a.h" 2',
    '# 2 "src/impl.c" 2',
    f'#include "a.h"{TRACE}',
    "int x;",
])
GCC_TEXT = "\n".join([
    '# 0 "src/impl.c"',
    '# 0 "<built-in>"',
    '# 0 "<command-line>"',
    '# 1 "/usr/include/stdc-predef.h" 1 3 4',
    '# 0 "<command-line>" 2',
    '# 1 "src/impl.c"',
    '# 1 "include/a.h" 1',
    '# 1 "include/b.h" 1',
    "",
    '# 2 "include/a.h" 2',
    '# 2 "src/impl.c" 2',
])


def test_a_clang_trace_records_each_directive_its_parent_and_whether_it_entered():
    trace = include_trace(CLANG_TEXT, directive_lines=True)
    assert trace.spans == [
        TracedSpan("include/forced.h", False, None, True),
        TracedSpan("include/a.h", False, MAIN_FILE, False),
        TracedSpan("/usr/include/stdint.h", True, 1, False),
    ]
    assert trace.directives == [TracedDirective(None, 0), TracedDirective(MAIN_FILE, 1), TracedDirective(1, 2), TracedDirective(MAIN_FILE)]


def test_a_gcc_trace_keeps_command_line_entries_out_of_the_main_file():
    trace = include_trace(GCC_TEXT, directive_lines=False)
    assert [(span.name, span.parent, span.empty) for span in trace.spans] == [
        ("/usr/include/stdc-predef.h", None, True),
        ("include/a.h", MAIN_FILE, False),
        ("include/b.h", 1, True),
    ]
    assert trace.directives == []


def test_a_linemarker_shaped_name_starting_with_a_bracket_is_a_file():
    trace = include_trace('# 1 "src/impl.c"\n# 1 "<inc/skew.h" 1\n', directive_lines=False)
    assert [span.name for span in trace.spans] == ["<inc/skew.h"]


def test_the_trace_options_go_before_the_source():
    argv = include_trace_argv(["clang", "-std=c17", "-E", SOURCE], Path("/run/build/list.txt"))
    assert argv[-1] == SOURCE and argv[2] == "-E"
    assert argv[3:-1] == ["-dI", "-w", "-H", "-fshow-skipped-includes", "-Xclang", "-header-include-file", "-Xclang", "/run/build/list.txt"]


def _context(tmp_path: Path, files: dict[str, str] | None = None) -> SimpleNamespace:
    snapshot = tmp_path / "snapshot"
    for rel, text in {"src/impl.c": "int x;\n", "include/a.h": "", "include/b.h": "", **(files or {})}.items():
        (snapshot / rel).parent.mkdir(parents=True, exist_ok=True)
        (snapshot / rel).write_text(text)
    return SimpleNamespace(snapshot_dir=snapshot, run_dir=tmp_path / "run", project_root=tmp_path / "project")


def _clang(*steps: tuple[str, str, bool]) -> tuple[str, list[str]]:
    lines = ['# 1 "src/impl.c"']
    for spelled, path, entered in steps:
        lines.append(f'#include "{spelled}"{TRACE}')
        if entered:
            lines += [f'# 1 "{path}" 1', "", '# 2 "src/impl.c" 2']
    return "\n".join(lines), [path for _, path, _ in steps]


def _gcc(*entries: tuple[str, str]) -> str:
    lines = ['# 0 "src/impl.c"']
    for path, body in entries:
        lines += [f'# 1 "{path}" 1', body, '# 2 "src/impl.c" 2']
    return "\n".join(lines)


def _compare(ctx, clang: tuple[str, list[str]], gcc: str, *, verifier: Verifier = Verifier.CBMC) -> IncludeComparison:
    return compare_includes(ctx, SOURCE, clang[0], clang[1], gcc, verifier=verifier)


ENTER_A = ("a.h", "include/a.h", True)
SKIP_A = ("a.h", "include/a.h", False)
SKIP_B = ("b.h", "include/b.h", False)


def test_a_gcc_reentry_where_clang_skipped_the_same_file_is_left_out(tmp_path):
    ctx = _context(tmp_path)
    assert _compare(ctx, _clang(ENTER_A, SKIP_A), _gcc(("include/a.h", "int a;"), ("include/a.h", ""))) == IncludeComparison()


def test_a_gcc_reentry_that_prints_text_is_compared(tmp_path):
    ctx = _context(tmp_path)
    comparison = _compare(ctx, _clang(ENTER_A, SKIP_A), _gcc(("include/a.h", "int a;"), ("include/a.h", "int a;")))
    assert comparison.first_difference == 2 and comparison.by_verifier == ("include/a.h",)


def test_a_gcc_reentry_of_another_file_than_clang_skipped_is_compared(tmp_path):
    ctx = _context(tmp_path)
    clang = _clang(ENTER_A, ("b.h", "include/b.h", True), SKIP_B)
    gcc = _gcc(("include/a.h", "int a;"), ("include/b.h", "int b;"), ("include/a.h", ""))
    assert _compare(ctx, clang, gcc).by_verifier == ("include/a.h",)


def test_a_header_only_gcc_enters_is_a_difference(tmp_path):
    ctx = _context(tmp_path)
    comparison = _compare(ctx, _clang(ENTER_A, SKIP_A), _gcc(("include/a.h", "int a;"), ("/usr/include/limits.h", "")))
    assert comparison.first_difference == 2 and comparison.by_verifier == ("/usr/include/limits.h",)


def test_system_headers_outside_the_snapshot_are_not_compared(tmp_path):
    ctx = _context(tmp_path)
    clang = ('# 1 "src/impl.c"\n#include <limits.h>' + TRACE + '\n# 1 "/clang/include/limits.h" 1 3\n# 2 "src/impl.c" 2',
             ["/clang/include/limits.h"])
    gcc = '# 0 "src/impl.c"\n# 1 "/gcc/include/limits.h" 1 3 4\n# 1 "/gcc/include/syslimits.h" 1 3 4\n# 2 "src/impl.c" 2'
    assert _compare(ctx, clang, gcc) == IncludeComparison()


def test_a_project_file_outside_the_snapshot_is_compared_even_if_it_counts_as_a_system_header(tmp_path):
    ctx = _context(tmp_path)
    copied = str(ctx.project_root / "include/b.h")
    gcc = f'# 0 "src/impl.c"\n# 1 "{copied}" 1 3 4\nint b;\n# 2 "src/impl.c" 2'
    assert _compare(ctx, _clang(), gcc).by_verifier == (copied,)


def test_frama_c_comparisons_count_only_snapshot_files(tmp_path):
    ctx = _context(tmp_path)
    gcc = _gcc(("include/a.h", "int a;"), ("/opt/libc/stdio.h", "int p;"))
    assert _compare(ctx, _clang(ENTER_A), gcc, verifier=Verifier.FRAMA_C) == IncludeComparison()
    assert _compare(ctx, _clang(ENTER_A), gcc).by_verifier == ("/opt/libc/stdio.h",)


def test_a_lexically_divergent_project_file_allows_no_left_out_reentry(tmp_path):
    ctx = _context(tmp_path, {"include/a.h": "int a; ??/\n"})
    comparison = _compare(ctx, _clang(ENTER_A, SKIP_A), _gcc(("include/a.h", "int a;"), ("include/a.h", "")))
    assert comparison.first_difference == 2


@pytest.mark.parametrize(
    "clang, problem",
    [
        (("# 1 \"src/impl.c\"\n#include \"a.h\"" + TRACE, []), "clang listed 0 includes for 1 include directives"),
        (_clang(("a.h", "include/b.h", True)), "clang listed include/b.h where its text enters include/a.h"),
        (_clang(SKIP_A), "clang listed a skipped include of include/a.h before entering it"),
    ],
)
def test_an_include_trace_that_does_not_fit_clang_text_is_a_problem(tmp_path, clang, problem):
    text, listed = clang
    if listed and listed[0] == "include/b.h":
        text = text.replace('# 1 "include/b.h" 1', '# 1 "include/a.h" 1')
    comparison = _compare(_context(tmp_path), (text, listed), _gcc())
    assert comparison.trace_problem == problem


def test_a_one_letter_string_in_a_project_file_still_allows_left_out_reentries(tmp_path):
    ctx = _context(tmp_path, {"include/a.h": 'const char *side = "R";\n/* "LR", right??(yes */\n'})
    assert _compare(ctx, _clang(ENTER_A, SKIP_A), _gcc(("include/a.h", "int a;"), ("include/a.h", ""))) == IncludeComparison()


@pytest.mark.parametrize("marker", ['# 1 "<command line>" 1\n', '#line 7 "include/b.h"\n', "%:line 3\n", "??=line 3\n"])
def test_a_project_file_that_sets_line_markers_cannot_be_compared(tmp_path, marker):
    ctx = _context(tmp_path, {"include/a.h": marker})
    comparison = _compare(ctx, _clang(ENTER_A), _gcc(("include/a.h", "int a;")))
    assert comparison.unit_problem is not None and comparison.unit_problem.startswith("include/a.h sets line markers")


def test_c23_conditionals_stop_only_the_frama_c_comparison(tmp_path):
    ctx = _context(tmp_path, {"include/a.h": "#if 0\n#elifndef A_SEEN\n#define A_SEEN\n#endif\n"})
    clang, gcc = _clang(ENTER_A), _gcc(("include/a.h", "int a;"))
    assert _compare(ctx, clang, gcc) == IncludeComparison()
    problem = _compare(ctx, clang, gcc, verifier=Verifier.FRAMA_C).unit_problem
    assert problem is not None and "#elifdef or #elifndef" in problem


def test_entries_through_proc_or_dev_cannot_be_compared(tmp_path):
    comparison = _compare(_context(tmp_path), _clang(ENTER_A), _gcc(("/proc/self/cwd/include/a.h", "int a;")))
    assert comparison.aliased == ("/proc/self/cwd/include/a.h",)
    summary = entered_files_summary(SOURCE, "cbmc --preprocess", "cbmc", comparison, CONSEQUENCE)
    assert ALIASED_ENTRY_CONSEQUENCE in summary


@pytest.mark.parametrize(
    "name, cwd, alias",
    [
        ("/proc/self/cwd/include/a.h", "/run/snapshot", True),
        ("//proc/self/cwd/a.h", "/run/snapshot", True),
        ("/proc/self/cwd/../../src/a.c", "/run/snapshot", True),
        ("../../usr/../dev/fd/../cwd/a.c", "/run/snapshot", True),
        ("../process/a.h", "/run/snapshot", False),
        ("/usr/include/proc/a.h", "/run/snapshot", False),
        ("include/a.h", "/dev/shm/snapshot", False),
    ],
)
def test_a_path_that_passes_through_proc_or_dev_is_an_alias(name, cwd, alias):
    assert enters_alias(name, cwd) is alias


def test_the_summary_names_the_first_different_include():
    comparison = IncludeComparison(first_difference=1, by_clang=("include/b/skew.h",), by_verifier=("include/a/skew.h",))
    summary = entered_files_summary(SOURCE, "cbmc --preprocess", "cbmc", comparison, CONSEQUENCE)
    assert summary == (
        "clang -E and cbmc --preprocess of src/impl.c enter different files from include 2 "
        "(clang: include/b/skew.h; cbmc: include/a/skew.h), no verdict"
    )
    assert entered_files_summary(SOURCE, "cbmc --preprocess", "cbmc", IncludeComparison(), CONSEQUENCE) is None
