from __future__ import annotations

import json
import textwrap
from pathlib import Path

import pytest

from leanc.backends.lean import gate as lean_gate
from leanc.backends.lean.checker import parse_checker_output
from leanc.backends.lean.steps import module_olean_path
from leanc.backends.lean.theorems import TheoremResult, settle_theorem
from leanc.foundation.status import Outcome
from leanc.toolchain.lean import find_lean

from lean_support import forge_olean, gate, module_olean, patched_source, project, tamper, theorem, unproved

SPEC_MODULE = "Spec"
PROOF_MODULE = "Proofs"
FLAGGED = "true"
UNFLAGGED = "false"
SWITCH = "inductive Switch where | on | off\n"
SWITCH_IS_ON = "Switch.rec (motive := fun _ => Prop) True False Switch.on"
NEVER_SPEC = "namespace T\ndef never : Prop := False\nend T\n"
NEVER_PROOFS = f"import Spec\nnamespace T.P\n{SWITCH}theorem never_proof : {SWITCH_IS_ON} := trivial\nend T.P\n"
NEVER = [{"name": "never", "statement": "T.never", "proof": "T.P.never_proof"}]
PROOF_RECURSOR = "T.P.Switch.rec"
STARTED_SPEC = f"namespace T\n{SWITCH}def started : Prop := {SWITCH_IS_ON}\nend T\n"
STARTED_PROOFS = "import Spec\ntheorem T.P.started_proof : T.started := trivial\n"
STARTED = [{"name": "started", "statement": "T.started", "proof": "T.P.started_proof"}]
SPEC_RECURSOR = "T.Switch.rec"
UNSAFE_SEARCH = "    if copies.any (fun ci => ci.isUnsafe || ci.isPartial) then unsafes := unsafes.push c\n"
PROOF_REFUSAL = f"the proof depends on unsafe or partial constants (no kernel replay checks them): ['{PROOF_RECURSOR}']"
STATEMENT_REFUSAL = "started (T.started): the statement itself depends on unsafe or partial constants"
RECURSIVE_SPEC = textwrap.dedent(
    """\
    namespace T

    partial def collatz (n : Nat) : Nat :=
      if n ≤ 1 then 0 else collatz (if n % 2 = 0 then n / 2 else 3 * n + 1) + 1

    def ack : Nat → Nat → Nat
      | 0, n => n + 1
      | m + 1, 0 => ack m 1
      | m + 1, n + 1 => ack m (ack (m + 1) n)
    termination_by m n => (m, n)

    def same_steps : Prop := ∀ n : Nat, n = 2 → collatz n = collatz 2
    def small_ack : Prop := ack 1 1 = 3

    end T
    """
)
RECURSIVE_PROOFS = textwrap.dedent(
    """\
    import Spec

    theorem T.P.same_steps_proof : T.same_steps := fun n h => by rw [h]
    theorem T.P.small_ack_proof : T.small_ack := by simp [T.small_ack, T.ack]
    """
)
RECURSIVE = [
    {"name": "same_steps", "statement": "T.same_steps", "proof": "T.P.same_steps_proof"},
    {"name": "small_ack", "statement": "T.small_ack", "proof": "T.P.small_ack_proof"},
]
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
TWO_SPEC = "namespace T\ndef same : Prop := 2 = 2\nend T\n"
TWO_PROOFS = "import Spec\ndef T.P.two : Nat := 2\ntheorem T.P.same_proof : T.same := (rfl : T.P.two = 2)\n"
TWO = [{"name": "same", "statement": "T.same", "proof": "T.P.same_proof"}]
PROOF_DEFINITION = "T.P.two"
FLAG_DEFINITION_PARTIAL = textwrap.dedent(
    """\
    import Lean
    open Lean

    def main (args : List String) : IO UInt32 := do
      let [src, dst, modName, definition] := args | return 2
      let (mod, _) ← readModuleData src
      let constants := mod.constants.map fun ci => match ci with
        | .defnInfo v => if v.name == definition.toName then .defnInfo { v with safety := .partial } else ci
        | _ => ci
      saveModuleData dst modName.toName { mod with constants }
      return 0
    """
)


@pytest.fixture
def needs_lean(needs_bwrap):
    if find_lean() is None:
        pytest.skip("Lean 4 toolchain not installed")


def _swap_in_proofs(monkeypatch, work: Path, flagged: str) -> None:
    def swap(proofs, spec_out: Path, work: Path) -> None:
        olean = module_olean(proofs, PROOF_MODULE)
        forge_olean(olean, work / "forge", SWAP_RECURSOR_RULES, PROOF_MODULE, PROOF_RECURSOR, flagged)

    monkeypatch.setattr(lean_gate, "lean_source_violations", lambda *a, **k: [])
    tamper(monkeypatch, work, before_replay=swap)


def _swap_in_spec(proofs, spec_out: Path, work: Path) -> None:
    olean = spec_out / module_olean_path(SPEC_MODULE)
    forge_olean(olean, work / "forge", SWAP_RECURSOR_RULES, SPEC_MODULE, SPEC_RECURSOR, FLAGGED)


def _flag_partial_in_proofs(proofs, spec_out: Path, work: Path) -> None:
    olean = module_olean(proofs, PROOF_MODULE)
    forge_olean(olean, work / "forge", FLAG_DEFINITION_PARTIAL, PROOF_MODULE, PROOF_DEFINITION)


def _never_gate(tmp_path: Path):
    root, spec = project(tmp_path, NEVER_PROOFS, spec_lean=NEVER_SPEC, theorems=NEVER)
    res, _ = gate(root, spec)
    return res


def test_a_false_statement_through_an_unsafe_recursor_is_not_proved(tmp_path, needs_lean, monkeypatch):
    _swap_in_proofs(monkeypatch, tmp_path, FLAGGED)
    res = _never_gate(tmp_path)
    assert res.details["replay"]["modules"] == {PROOF_MODULE: "ok"}
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    assert PROOF_REFUSAL in unproved(res)["never"]


def test_the_unsafe_search_is_what_refuses_the_false_statement(tmp_path, needs_lean, monkeypatch):
    _swap_in_proofs(monkeypatch, tmp_path, FLAGGED)
    monkeypatch.setattr(lean_gate, "CHECKER_SOURCE", patched_source([(UNSAFE_SEARCH, "")]))
    res = _never_gate(tmp_path)
    assert res.outcome is Outcome.PASS, res.summary


def test_the_same_recursor_without_the_unsafe_flag_is_rejected_by_the_replay(tmp_path, needs_lean, monkeypatch):
    _swap_in_proofs(monkeypatch, tmp_path, UNFLAGGED)
    res = _never_gate(tmp_path)
    assert res.details["replay"]["modules"] == {PROOF_MODULE: "rejected"}
    assert res.outcome is not Outcome.PASS and not theorem(res, "never")["proved"]


def test_the_untouched_module_does_not_prove_the_false_statement(tmp_path, needs_lean, monkeypatch):
    monkeypatch.setattr(lean_gate, "lean_source_violations", lambda *a, **k: [])
    res = _never_gate(tmp_path)
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    assert "the kernel rejected the proof" in unproved(res)["never"]


def test_a_proof_through_a_definition_flagged_partial_behind_the_replay_is_not_proved(tmp_path, needs_lean, monkeypatch):
    tamper(monkeypatch, tmp_path, after_replay=_flag_partial_in_proofs)
    root, spec = project(tmp_path, TWO_PROOFS, spec_lean=TWO_SPEC, theorems=TWO)
    res, _ = gate(root, spec)
    assert res.details["replay"]["modules"] == {PROOF_MODULE: "ok"}
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    assert f"no kernel replay checks them): ['{PROOF_DEFINITION}']" in unproved(res)["same"]


def test_a_statement_through_an_unsafe_recursor_is_a_spec_error(tmp_path, needs_lean, monkeypatch):
    tamper(monkeypatch, tmp_path, before_replay=_swap_in_spec)
    root, spec = project(tmp_path, STARTED_PROOFS, spec_lean=STARTED_SPEC, theorems=STARTED)
    res, _ = gate(root, spec)
    assert res.outcome is Outcome.ERROR, res.summary
    assert STATEMENT_REFUSAL in res.summary


@pytest.mark.parametrize(
    "spec_lean,proofs,theorems",
    [(STARTED_SPEC, STARTED_PROOFS, STARTED), (RECURSIVE_SPEC, RECURSIVE_PROOFS, RECURSIVE)],
    ids=["recursor", "partial-and-well-founded"],
)
def test_honest_recursive_definitions_are_proved(tmp_path, needs_lean, spec_lean, proofs, theorems):
    root, spec = project(tmp_path, proofs, spec_lean=spec_lean, theorems=theorems)
    res, _ = gate(root, spec)
    assert res.outcome is Outcome.PASS, res.summary


def test_a_missing_constant_is_named_before_an_unsafe_one():
    fields = {"status": "checked", "detail": "", "axioms": [], "missing": ["T.gone"], "unsafe": ["T.u"], "walked": 2}
    output = parse_checker_output(json.dumps({"leanc": "n", "idx": 0, **fields}), "n", 1)
    result = TheoremResult("t", "T.s", "T.p")
    settle_theorem(result, output.reports[0], {})
    assert not result.proved and "missing from the environment: ['T.gone']" in result.reason
