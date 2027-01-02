from __future__ import annotations

import os
import subprocess
import textwrap
from pathlib import Path

from leanc.backends.lean import CHECKER_SOURCE, run_lean
from leanc.backends.lean import gate as lean_gate
from leanc.backends.lean.second_kernel import SecondOpinion
from leanc.backends.lean.steps import module_olean_path
from leanc.specs.model import Spec
from leanc.toolchain.context import VerifyOptions, make_context
from leanc.toolchain.lean import find_lean

FORGE_TIMEOUT_S = 300
CHECKER_IMPORT_LINES = ["import Lean.CoreM", "import Lean.Replay", "import Lean.Util.CollectAxioms"]
FRESH_REPLAY_OFF = ("let fresh ← replayed env projectMods", "let fresh : Except String Environment := .ok env")
SPEC_LEAN = textwrap.dedent(
    """\
    namespace T

    def double (n : Nat) : Nat := n + n

    def double_even : Prop := ∀ n : Nat, double n % 2 = 0
    def double_mono : Prop := ∀ a b : Nat, a ≤ b → double a ≤ double b
    def four : Prop := (2 : Nat) + 2 = 4

    end T
    """
)

GOOD_PROOFS = textwrap.dedent(
    """\
    import Spec

    namespace T.P
    open T

    -- no sorry here: this comment must not trip the policy
    theorem double_even_proof : double_even := by
      intro n; unfold double; omega

    theorem double_mono_proof : double_mono := by
      intro a b h; unfold double; omega

    theorem four_proof : four := by unfold four; decide

    end T.P
    """
)

THEOREMS = [
    {"name": "double_even", "statement": "T.double_even", "proof": "T.P.double_even_proof"},
    {"name": "double_mono", "statement": "T.double_mono", "proof": "T.P.double_mono_proof"},
    {"name": "four", "statement": "T.four", "proof": "T.P.four_proof"},
]

SWITCH = "inductive Switch where | on | off\n"
NEVER_SPEC = "namespace T\ndef never : Prop := False\nend T\n"
NEVER = [{"name": "never", "statement": "T.never", "proof": "T.P.never_proof"}]
SWAP_RECURSOR_RULES = textwrap.dedent(
    """\
    import Lean
    open Lean

    def swapped (flagged : Bool) (v : RecursorVal) : RecursorVal :=
      match v.rules with
      | [first, second] =>
        { v with isUnsafe := flagged, rules := [{ first with rhs := second.rhs }, { second with rhs := first.rhs }] }
      | _ => v

    def main (args : List String) : IO UInt32 := do
      let [src, dst, modName, recursor, flagged] := args | return 2
      let (mod, _) ← readModuleData src
      let constants := mod.constants.map fun ci => match ci with
        | .recInfo v => if v.name == recursor.toName then .recInfo (swapped (flagged == "true") v) else ci
        | _ => ci
      saveModuleData dst modName.toName { mod with constants }
      return 0
    """
)


def make_spec(proofs: list[str] | None = None, theorems: list[dict] | None = None, **lean_extra) -> Spec:
    return Spec.model_validate(
        {
            "spec_id": "lean-test",
            "version": 1,
            "title": "lean gate test",
            "requirement": "test",
            "target": {"function": "f", "signature": "int f(int x)", "returns": {"type": "int"}},
            "sources": {"editable": ["src/f.c"], "headers": ["include/f.h"], "include_dirs": ["include"]},
            "lean": {
                "spec_file": "lean/Spec.lean",
                "proofs": proofs or ["lean/Proofs.lean"],
                "theorems": theorems or THEOREMS,
                "timeout_s": 120,
                **lean_extra,
            },
            "gates": ["compile", "lean"],
        }
    )


def project(tmp_path: Path, proofs: dict[str, str] | str = GOOD_PROOFS, spec_lean: str = SPEC_LEAN,
            **spec_kw) -> tuple[Path, Spec]:
    root = tmp_path / "proj"
    (root / "lean").mkdir(parents=True)
    (root / "src").mkdir()
    (root / "include").mkdir()
    (root / "include" / "f.h").write_text("int f(int x);\n")
    (root / "src" / "f.c").write_text('#include "f.h"\nint f(int x) { return x; }\n')
    (root / "lean" / "Spec.lean").write_text(spec_lean)
    if isinstance(proofs, str):
        proofs = {"lean/Proofs.lean": proofs}
    for rel, text in proofs.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    spec = make_spec(proofs=list(proofs), **spec_kw)
    return root, spec


def gate(root: Path, spec: Spec, run: str = "run"):
    ctx = make_context(spec, root, root / ".leanc" / run, VerifyOptions())
    return run_lean(ctx), ctx


def theorem(res, name: str) -> dict:
    return next(t for t in res.details["theorems"] if t["name"] == name)


def rules(res) -> list[str]:
    return [found.rule_id for found in res.diagnostics]


def unproved(res) -> dict[str, str]:
    return {f.property_id: f.description for f in res.failures if f.kind == "unproved"}


def patched_source(replacements: list[tuple[str, str]]) -> str:
    source = CHECKER_SOURCE
    for old, new in replacements:
        assert source.count(old) == 1, old
        source = source.replace(old, new)
    return source


def forge_olean(olean: Path, work: Path, source: str, *arguments: str) -> None:
    tc = find_lean()
    work.mkdir()
    (work / "Forge.lean").write_text(source, encoding="utf-8")
    forged = work / "forged.olean"
    run = subprocess.run(
        [tc.lean, "--run", "Forge.lean", str(olean), str(forged), *arguments],
        cwd=work, env={"LEAN_PATH": tc.lib_dir, "PATH": os.environ["PATH"]},
        capture_output=True, text=True, timeout=FORGE_TIMEOUT_S, check=False,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    os.replace(forged, olean)


def without_second_kernel(monkeypatch) -> None:
    monkeypatch.setattr(lean_gate, "second_opinion", lambda *a: SecondOpinion(not_rechecked="switched off"))


def module_olean(proofs, module: str) -> Path:
    proof = next(proof for proof in proofs if proof.module == module)
    return proof.out_dir / module_olean_path(proof.module)


def untouched(proofs, spec_out: Path, work: Path) -> None:
    return None


def tamper(monkeypatch, work: Path, *, before_replay=untouched, after_replay=untouched) -> None:
    replay = lean_gate._LeanRun._replay_in_kernel

    def tampered_replay(self, compiled, spec_out):
        before_replay(compiled, spec_out, work)
        kept = replay(self, compiled, spec_out)
        after_replay(kept, spec_out, work)
        return kept

    monkeypatch.setattr(lean_gate._LeanRun, "_replay_in_kernel", tampered_replay)
