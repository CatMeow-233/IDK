from __future__ import annotations

import os
import subprocess
import textwrap
from pathlib import Path

import pytest

from leanc.backends.lean import CHECKER_SOURCE
from leanc.toolchain.lean import LeanToolchain, find_lean

from lean_support import CHECKER_IMPORT_LINES

LEAN_TIMEOUT_S = 300
WHOLE_LEAN_IMPORT = "import Lean\n"
SAME_CONSTANTS = "differing 0 0"
COMPARE_SOURCE = textwrap.dedent(
    """\
    import Lean
    open Lean

    def differing (first second : ModuleData) : Nat := Id.run do
      let mut known : Std.HashMap Name ConstantInfo := {}
      for ci in second.constants do known := known.insert ci.name ci
      let mut count := 0
      for ci in first.constants do
        let same := match known[ci.name]? with
          | some other => ci.type == other.type && ci.levelParams == other.levelParams &&
              ci.value? (allowOpaque := true) == other.value? (allowOpaque := true)
          | none => false
        unless same do count := count + 1
      return count

    def main (args : List String) : IO UInt32 := do
      let [first, second] := args | return 2
      let (a, _) ← readModuleData first
      let (b, _) ← readModuleData second
      if a.constants.isEmpty then return 3
      IO.println s!"differing {differing a b} {differing b a}"
      return 0
    """
)


@pytest.fixture
def toolchain() -> LeanToolchain:
    found = find_lean()
    if found is None:
        pytest.skip("Lean 4 toolchain not installed")
    return found


def _lean(toolchain: LeanToolchain, work: Path, *arguments: str) -> str:
    done = subprocess.run(
        [toolchain.lean, *arguments], cwd=work, env={"LEAN_PATH": toolchain.lib_dir, "PATH": os.environ["PATH"]},
        capture_output=True, text=True, timeout=LEAN_TIMEOUT_S, check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout.strip()


def test_the_checker_has_the_same_kernel_constants_as_under_import_lean(tmp_path, toolchain):
    narrow = "".join(f"{line}\n" for line in CHECKER_IMPORT_LINES)
    assert CHECKER_SOURCE.startswith(narrow)
    whole = WHOLE_LEAN_IMPORT + CHECKER_SOURCE.removeprefix(narrow)
    for name, source in (("narrow", CHECKER_SOURCE), ("whole", whole)):
        (tmp_path / f"{name}.lean").write_text(source, encoding="utf-8")
        _lean(toolchain, tmp_path, "-o", f"{name}.olean", f"{name}.lean")
    (tmp_path / "Compare.lean").write_text(COMPARE_SOURCE, encoding="utf-8")
    assert _lean(toolchain, tmp_path, "--run", "Compare.lean", "narrow.olean", "whole.olean") == SAME_CONSTANTS
