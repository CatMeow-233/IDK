from __future__ import annotations

import json
import re
from pathlib import Path

from leanc.backends.wp import gate as wp_gate
from leanc.backends.wp.build_target import DUMP_MACHINE_FLAG, BuildTarget
from leanc.foundation.runner import ProcResult
from leanc.specs.model import Spec
from leanc.toolchain.context import BackendContext, make_context
from leanc.toolchain.framac import FramaC

X86_64_TARGET = BuildTarget("x86_64-pc-linux-gnu", "x86_64")

ADD_H = """\
#ifndef ADD_H
#define ADD_H
{contract}
int add(int a, int b);
#endif
"""

GOOD_CONTRACT = """\
/*@ requires -1000 <= a <= 1000 && -1000 <= b <= 1000;
    assigns \\nothing;
    ensures \\result == a + b; */"""

ADD_C = '#include "add.h"\n\nint add(int a, int b)\n{\n    return a + b;\n}\n'

def make_project(
    tmp_path: Path,
    *,
    header: str,
    src: str,
    function: str = "add",
    header_name: str = "add.h",
    wp: dict | None = None,
    name: str = "proj",
) -> BackendContext:
    root = tmp_path / name
    (root / "include").mkdir(parents=True, exist_ok=True)
    (root / "src").mkdir(parents=True, exist_ok=True)
    (root / "include" / header_name).write_text(header)
    (root / "src" / "impl.c").write_text(src)
    data = {
        "spec_id": "wp-unit",
        "version": 1,
        "title": "wp unit test",
        "requirement": "test",
        "target": {"function": function, "signature": f"int {function}(...)", "returns": {"type": "int"}},
        "sources": {"editable": ["src/impl.c"], "headers": [f"include/{header_name}"], "include_dirs": ["include"]},
        "wp": {"provers": ["alt-ergo"], "prover_timeout_s": 2, "timeout_s": 120, **(wp or {})},
        "gates": ["compile", "wp"],
    }
    spec = Spec.model_validate(data)
    return make_context(spec, root, root / ".leanc" / "runs" / "r1")


KEPT_UNIT_NAME = "impl.c0001.i"
KEPT_PASS_SUFFIX = "0002.pp"
HEADER_INCLUDE_FILE = "-header-include-file"
ENTERED_NAME_RE = re.compile(r'^# \d+ "([^"]*)" 1', re.MULTILINE)


class FakeFramaC:
    def __init__(self, goals, console, *, exit_code=0, timed_out=False, truncated=False, kept=True, clang_text=None):
        self.goals, self.console, self.kept, self.clang_text = goals, console, kept, clang_text
        self.exit_code, self.timed_out, self.truncated = exit_code, timed_out, truncated

    def __call__(self, ctx_self, argv, **kw):
        if argv[-1] == DUMP_MACHINE_FLAG:
            return ProcResult(argv=list(argv), cwd=str(kw.get("cwd")), exit_code=0, signal=None, timed_out=False,
                              output_truncated=False, duration_s=0.0, stdout=X86_64_TARGET.triple + "\n", stderr="")
        if "-E" in argv:
            text = self.clang_text or f'# 1 "{argv[-1]}"\n'
            entered = [name for name in ENTERED_NAME_RE.findall(text) if not name.startswith("<")]
            Path(argv[argv.index(HEADER_INCLUDE_FILE) + 2]).write_text("".join(f"{name}\n" for name in entered))
            return ProcResult(argv=list(argv), cwd=str(kw.get("cwd")), exit_code=0, signal=None, timed_out=False,
                              output_truncated=False, duration_s=0.0, stdout=text, stderr="")
        if "-wp-report-json" in argv and self.kept:
            Path(kw["env_extra"]["TMPDIR"], KEPT_UNIT_NAME).write_text(f'# 0 "{argv[-1]}"\n')
            Path(kw["env_extra"]["TMPDIR"], KEPT_UNIT_NAME + KEPT_PASS_SUFFIX).write_text(f'# 0 "{argv[-1]}"\n')
        if "-wp-report-json" in argv and self.goals is not None:
            Path(argv[argv.index("-wp-report-json") + 1]).write_text(json.dumps(self.goals))
        return ProcResult(argv=list(argv), cwd=str(kw.get("cwd")), exit_code=self.exit_code, signal=None,
                          timed_out=self.timed_out, output_truncated=self.truncated, duration_s=0.1,
                          stdout=self.console, stderr="")


def fake_goal(name, *, passed=True, verdict="valid", smoke=False, **kw):
    return {"goal": f"typed_add_{name}", "property": f"add_{name}", "file": "src/impl.c", "line": 3,
            "function": "add", "smoke": smoke, "passed": passed, "verdict": verdict, "provers": [], **kw}


PASSING = [fake_goal("ensures"), fake_goal("assigns"), fake_goal("assert_rte_signed_overflow"),
           fake_goal("wp_smoke_default_requires", smoke=True, verdict="timeout")]
PASS_CONSOLE = "[wp] 4 goals scheduled\n[wp] Proved goals:    6 / 6\n  Terminating:     1\n  Unreachable:     1\n" \
               "  Qed:             3\n  Smoke Tests:     1 / 1\n"


def fake_framac_installer(tmp_path, monkeypatch):
    fc = FramaC(frama_c="/fake/bin/frama-c", real="/fake/bin/frama-c", bin_dir="/fake/bin", prefix="/fake",
                       why3=None)
    monkeypatch.setattr(wp_gate, "find_framac", lambda: fc)
    monkeypatch.setattr(wp_gate, "tool_version", lambda path, flag="--version": "33.0 (Arsenic)")

    def install(goals, console, **kw):
        fake = FakeFramaC(goals, console, **kw)
        monkeypatch.setattr(BackendContext, "run", lambda self, argv, **kwargs: fake(self, argv, **kwargs))
        return make_project(tmp_path, header=ADD_H.format(contract=GOOD_CONTRACT), src=ADD_C)

    return install
