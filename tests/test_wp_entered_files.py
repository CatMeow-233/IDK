from __future__ import annotations

from pathlib import Path

import pytest
from header_map_support import header_map

from leanc.backends.cbmc.text_agreement import ENTERED_FILES_RULE_ID
from leanc.backends.wp import build_wp_argv, run_wp
from leanc.backends.wp.argv import CPP_COMMAND_FLAG, CPP_COMPLIANT_FLAG, KEEP_TEMP_FILES_FLAG
from leanc.backends.wp.entered_files import (
    ENTERED_FILES_CONSEQUENCE,
    entered_files_problem,
    frama_c_unit_files,
    reserved_name_problem,
)
from leanc.foundation.status import Outcome
from leanc.rules.include_trace import DIRECTIVE_TRACE_SUFFIX
from leanc.specs.model import Spec
from leanc.toolchain.context import BackendContext, make_context
from leanc.toolchain.framac import FramaC

ADD_H = """\
#ifndef ADD_H
#define ADD_H
/*@ requires -1000 <= a <= 1000 && -1000 <= b <= 1000;
    assigns \\nothing;
    ensures \\result == a + b; */
int add(int a, int b);
#endif
"""
SKEWED_ADD_C = '#include "add.h"\n#include "{cfg}"\n\nint add(int a, int b)\n{{\n    return a + b + LEANC_SKEW;\n}}\n'
SKEW_ZERO = "#define LEANC_SKEW 0\n"
SKEW_ONE = "#define LEANC_SKEW 1\n"
WORDSIZE_H = "#define __WORDSIZE 64\n#define __WORDSIZE_TIME64_COMPAT32 1\n#define __SYSCALL_WORDSIZE 64\n"
STDINT_ADD_C = '#include "add.h"\n#include <stdint.h>\n\nint add(int a, int b)\n{\n    return a + b;\n}\n'
GUARDED_SKEW = "#ifndef LEANC_SKEW\n#define LEANC_SKEW {}\n#endif\n"
FORGED_ENTRY_ADD_C = (
    '#include "add.h"\n/*\n# 1 "include/b/cfg.h" 1\n*/\n#include "cfg.h"\n#include "a/cfg.h"\n\n'
    "int add(int a, int b)\n{\n    return a + b + LEANC_SKEW;\n}\n"
)
ROOT_HEADER_ERROR = "#error the project root header was read\n"
FAKE_FRAMA_C = FramaC(frama_c="frama-c", real="frama-c", bin_dir="/x/bin", prefix="/x", why3=None)
REORDERED_COMMAND = "gcc -E -C -Iinclude %args %1 -o %2"


def _project(tmp_path: Path, files: dict[str, str | bytes], *, cfg: str, include_dirs: list[str]) -> BackendContext:
    root = tmp_path / "proj"
    contents = {"include/add.h": ADD_H, "src/impl.c": SKEWED_ADD_C.format(cfg=cfg), **files}
    for rel, text in contents.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        if isinstance(text, bytes):
            (root / rel).write_bytes(text)
        else:
            (root / rel).write_text(text)
    spec = Spec.model_validate({
        "spec_id": "wp-entered",
        "version": 1,
        "title": "wp entered files",
        "requirement": "test",
        "target": {"function": "add", "signature": "int add(int a, int b)", "returns": {"type": "int"}},
        "sources": {"editable": ["src/impl.c"], "headers": ["include/add.h", *files], "include_dirs": include_dirs},
        "wp": {"provers": ["alt-ergo"], "prover_timeout_s": 2, "timeout_s": 120},
        "gates": ["compile", "wp"],
    })
    return make_context(spec, root, root / ".leanc" / "runs" / "r1")


def test_frama_c_preprocesses_with_the_include_dirs_before_its_own_arguments(tmp_path):
    ctx = _project(tmp_path, {"include/cfg.h": SKEW_ZERO}, cfg="cfg.h", include_dirs=["include"])
    ctx.spec.compile.defines = ["LEANC_ONLY_CODE=1"]
    argv = build_wp_argv(ctx, FAKE_FRAMA_C, report_json=tmp_path / "r.json", work_dir=tmp_path / "w", why3_conf=tmp_path / "why3.conf", corrections=tmp_path / "c.cmxs")
    assert CPP_COMPLIANT_FLAG in argv and KEEP_TEMP_FILES_FLAG in argv
    assert argv[argv.index(CPP_COMMAND_FLAG) + 1] == REORDERED_COMMAND
    assert "-cpp-extra-args=-DLEANC_ONLY_CODE=1" in argv and not any("-I." in arg for arg in argv)


def test_project_files_named_like_frama_c_headers_are_rejected(tmp_path):
    clean = _project(tmp_path / "a", {"include/cfg.h": SKEW_ZERO}, cfg="cfg.h", include_dirs=["include"])
    reserved = _project(tmp_path / "b", {"include/__fc_machdep.h": SKEW_ZERO}, cfg="__fc_machdep.h", include_dirs=["include"])
    assert reserved_name_problem(clean.spec) is None
    assert "include/__fc_machdep.h" in reserved_name_problem(reserved.spec)


def test_kept_texts_are_keyed_by_their_main_file(tmp_path):
    ctx = _project(tmp_path, {"include/cfg.h": SKEW_ZERO}, cfg="cfg.h", include_dirs=["include"])
    kept = tmp_path / "kept"
    kept.mkdir()
    main = Path(ctx.snapshot_dir).resolve() / "src" / "impl.c"
    (kept / "impl.c1234.i").write_text(f'# 0 "{main}"\n# 0 "<built-in>"\nint x;\n')
    (kept / "impl.c1234.i5678.pp").write_text("annotation text\n")
    assert frama_c_unit_files(ctx, kept) == {"src/impl.c": kept / "impl.c1234.i"}
    (kept / "impl.c9999.i").write_text(f'# 0 "{main}"\nint y;\n')
    assert frama_c_unit_files(ctx, kept) == {}


def _clang_trace(*entries: tuple[str, bool]) -> tuple[str, list[str]]:
    lines = ['# 1 "src/impl.c"']
    for path, system in entries:
        lines += [f'#include "{path}"{DIRECTIVE_TRACE_SUFFIX}', f'# 1 "{path}" 1{" 3" if system else ""}', '# 2 "src/impl.c" 2']
    return "\n".join(lines), [path for path, _ in entries]


def _frama_c_text(*paths: str, prefix: str = "") -> str:
    return '# 0 "src/impl.c"\n' + prefix + "".join(f'# 1 "{path}" 1\n# 2 "src/impl.c" 2\n' for path in paths)


def test_the_comparison_reads_project_files_and_libc_names_in_order(tmp_path):
    ctx = _project(tmp_path, {"include/cfg.h": SKEW_ZERO}, cfg="cfg.h", include_dirs=["include"])
    clang = _clang_trace(("include/add.h", False), ("/usr/include/stdio.h", True), ("include/cfg.h", False))
    project_only = _clang_trace(("include/add.h", False), ("include/cfg.h", False))
    assert entered_files_problem(ctx, "src/impl.c", *clang, _frama_c_text("include/add.h", "/opt/libc/stdio.h", "include/cfg.h")) is None
    swapped = entered_files_problem(ctx, "src/impl.c", *clang, _frama_c_text("include/cfg.h", "/opt/libc/stdio.h", "include/add.h"))
    assert ENTERED_FILES_CONSEQUENCE in swapped and "from include 1 (clang: include/add.h" in swapped
    aliased = entered_files_problem(ctx, "src/impl.c", *project_only, _frama_c_text("/proc/self/cwd/include/cfg.h"))
    assert "/proc/self/cwd/include/cfg.h" in aliased
    commented = _frama_c_text("include/cfg.h", prefix='/*\n# 1 "include/add.h" 1\n*/\n')
    assert "(clang: include/add.h, include/cfg.h; Frama-C: include/cfg.h)" in entered_files_problem(ctx, "src/impl.c", *project_only, commented)
    backslashed = _frama_c_text("include/add.h", "include/cfg.h", prefix="#define LOCAL_NOTE \\\n")
    assert entered_files_problem(ctx, "src/impl.c", *project_only, backslashed) is None
    assert "wrote no include list" in entered_files_problem(ctx, "src/impl.c", project_only[0], None, backslashed)


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_a_project_root_header_no_longer_shadows_the_include_dirs(tmp_path):
    files = {"include/cfg.h": SKEW_ZERO, "cfg.h": ROOT_HEADER_ERROR}
    result = run_wp(_project(tmp_path, files, cfg="cfg.h", include_dirs=["include"]))
    assert result.outcome is Outcome.PASS, result.summary


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_a_header_named_like_a_frama_c_libc_header_is_the_projects(tmp_path):
    result = run_wp(_project(tmp_path, {"include/error.h": SKEW_ZERO}, cfg="error.h", include_dirs=["include"]))
    assert result.outcome is Outcome.PASS, result.summary


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_a_header_map_frama_c_ignores_is_an_error(tmp_path):
    files = {
        "include/a/cfg.h": SKEW_ZERO,
        "include/b/cfg.h": SKEW_ONE,
        "include/map.hmap": header_map({"cfg.h": "b/cfg.h"}),
    }
    result = run_wp(_project(tmp_path, files, cfg="cfg.h", include_dirs=["include/map.hmap", "include", "include/a"]))
    assert result.outcome is Outcome.ERROR, result.summary
    assert ENTERED_FILES_CONSEQUENCE in result.summary
    assert "(clang: include/b/cfg.h; Frama-C: include/a/cfg.h)" in result.summary
    assert [found.rule_id for found in result.diagnostics] == [ENTERED_FILES_RULE_ID]


@pytest.mark.usefixtures("needs_framac")
def test_a_project_header_with_a_name_of_frama_c_is_an_error_before_any_run(tmp_path):
    result = run_wp(_project(tmp_path, {"include/__fc_machdep.h": SKEW_ZERO}, cfg="__fc_machdep.h", include_dirs=["include"]))
    assert result.outcome is Outcome.ERROR and result.invocations == [], result.summary
    assert [found.rule_id for found in result.diagnostics] == ["frama-c-name"]


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_a_linemarker_frama_c_keeps_in_a_comment_is_not_an_entry(tmp_path):
    files = {
        "include/a/cfg.h": GUARDED_SKEW.format(0),
        "include/b/cfg.h": GUARDED_SKEW.format(1),
        "include/map.hmap": header_map({"cfg.h": "b/cfg.h"}),
    }
    ctx = _project(tmp_path, files, cfg="cfg.h", include_dirs=["include/map.hmap", "include", "include/a"])
    for root in (ctx.project_root, ctx.snapshot_dir):
        (root / "src" / "impl.c").write_text(FORGED_ENTRY_ADD_C)
    result = run_wp(ctx)
    assert result.outcome is Outcome.ERROR, result.summary
    assert "from include 2 (clang: include/b/cfg.h, include/a/cfg.h; Frama-C: include/a/cfg.h, include/a/cfg.h)" in result.summary


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_a_project_header_only_the_system_libc_includes_is_an_error(tmp_path):
    ctx = _project(tmp_path, {"include/bits/wordsize.h": WORDSIZE_H}, cfg="add.h", include_dirs=["include"])
    for root in (ctx.project_root, ctx.snapshot_dir):
        (root / "src" / "impl.c").write_text(STDINT_ADD_C)
    result = run_wp(ctx)
    assert result.outcome is Outcome.ERROR, result.summary
    assert "(clang: include/bits/wordsize.h" in result.summary and "; Frama-C: nothing)" in result.summary


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_a_project_path_frama_c_cannot_quote_is_an_error_before_it_runs(tmp_path):
    result = run_wp(_project(tmp_path / "My Projects" / "it's", {"include/cfg.h": SKEW_ZERO}, cfg="cfg.h", include_dirs=["include"]))
    assert result.outcome is Outcome.ERROR and "passes unquoted to its preprocessor command" in result.summary
    assert not any(invocation.tool == "frama-c" for invocation in result.invocations)


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_a_project_path_with_an_at_sign_and_a_comma_is_proved(tmp_path):
    result = run_wp(_project(tmp_path / "user@host" / "v1,2", {"include/cfg.h": SKEW_ZERO}, cfg="cfg.h", include_dirs=["include"]))
    assert result.outcome is Outcome.PASS, result.summary


C23_SKEW = "#if 0\n#elifndef LEANC_NO_SKEW\n#define LEANC_SKEW 1\n#else\n#define LEANC_SKEW 0\n#endif\n"


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_a_project_header_with_a_c23_conditional_is_an_error(tmp_path):
    result = run_wp(_project(tmp_path, {"include/cfg.h": C23_SKEW}, cfg="cfg.h", include_dirs=["include"]))
    assert result.outcome is Outcome.ERROR, result.summary
    assert "include/cfg.h uses #elifdef or #elifndef" in result.summary
