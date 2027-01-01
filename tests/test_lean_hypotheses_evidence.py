from __future__ import annotations

import textwrap

import pytest

from leanc.backends.lean import vacuity
from leanc.foundation.status import Outcome
from leanc.toolchain.lean import find_lean

from lean_support import gate, project

SPEC = textwrap.dedent(
    """\
    inductive Expr where
      | num (n : Int)
    namespace T
    inductive Color where | red | green | blue
    def code : Color → Nat
      | .red => 0 | .green => 1 | .blue => 2
    def clamp (x lo hi : Int) : Option Int := if hi < lo then none else some (max lo (min x hi))
    def Outside (f : Int → Int → Int → Option Int) : Prop := ∀ x lo hi : Int, lo ≤ x → x < lo → f x lo hi = none
    def between (x lo : Int) : Prop := lo ≤ x ∧ x < lo
    def direct : Prop := ∀ x lo hi : Int, lo ≤ x → x < lo → clamp x lo hi = none
    def named : Prop := Outside clamp
    def predicate : Prop := ∀ x lo hi : Int, between x lo → clamp x lo hi = none
    def matched : Prop := ∀ c : Color, code c = 5 → c = .red
    def through_the_model : Prop := ∀ x lo hi r : Int, clamp x lo hi = some r → r < lo → r = 7
    def far_away : Prop := ∀ x : Int, 1000 ≤ x → clamp x 0 5 = some 5
    def plain : Prop := ∀ n : Nat, n + 0 = n
    def fields : Prop := ∀ i : Fin 0, i.val = 7
    def excluded : Prop := ∀ x lo : Int, lo ≤ x → x < lo → False
    end T
    """
)
PROOFS = textwrap.dedent(
    """\
    import Spec
    namespace T.P
    theorem direct : T.direct := by intro x lo hi h1 h2; omega
    theorem named : T.named := by intro x lo hi h1 h2; omega
    theorem predicate : T.predicate := by intro x lo hi h; unfold T.between at h; omega
    theorem matched : T.matched := by intro c h; cases c <;> simp [T.code] at h
    theorem through_the_model : T.through_the_model := by
      intro x lo hi r h1 h2
      unfold T.clamp at h1
      split at h1
      · cases h1
      · cases h1; omega
    theorem far_away : T.far_away := by intro x h; unfold T.clamp; simp; omega
    theorem plain : T.plain := by intro n; rfl
    theorem fields : T.fields := by intro i; exact i.elim0
    theorem excluded : T.excluded := by intro x lo h1 h2; omega
    end T.P
    """
)
NOTHING_FOUND = "no contradiction found"
FINDINGS = {
    "direct": vacuity.CONTRADICTORY,
    "named": vacuity.CONTRADICTORY,
    "predicate": vacuity.CONTRADICTORY,
    "matched": vacuity.CONTRADICTORY,
    "through_the_model": vacuity.CONTRADICTORY,
    "far_away": NOTHING_FOUND,
    "plain": NOTHING_FOUND,
    "fields": NOTHING_FOUND,
    "excluded": "not examined: its conclusion is False",
}
FIRST_LINE_OF_THE_SEARCH = "  let env ← Lean.getEnv\n"
STOP_AT_PLAIN = '  if statement == `T.plain then throwError "stopped"\n'
SHORT_BUDGET_S = 0.1


@pytest.fixture
def needs_lean(needs_bwrap):
    if find_lean() is None:
        pytest.skip("Lean 4 toolchain not installed")


def passing_gate(tmp_path, names: list[str]):
    theorems = [{"name": name, "statement": f"T.{name}", "proof": f"T.P.{name}"} for name in names]
    root, spec = project(tmp_path, PROOFS, spec_lean=SPEC, theorems=theorems)
    res, _ = gate(root, spec)
    assert res.outcome is Outcome.PASS, res.summary
    (scope,) = res.details["assumptions"]
    return res, scope, {t["name"]: t["hypotheses"] for t in res.details["theorems"]}


def test_theorems_with_contradictory_hypotheses_are_named_in_a_pass(tmp_path, needs_lean):
    res, scope, findings = passing_gate(tmp_path, list(FINDINGS))
    assert findings == FINDINGS
    contradictory = ", ".join(name for name, finding in FINDINGS.items() if finding == vacuity.CONTRADICTORY)
    assert f"9/9 Lean theorem(s) about the model proved, 5 of them from contradictory hypotheses ({contradictory})" in res.summary
    assert f"a proof says nothing (searched with Lean's grind): {contradictory}; not examined: excluded;" in scope


def test_a_statement_that_stops_the_search_leaves_the_others_examined(tmp_path, needs_lean, monkeypatch):
    assert vacuity.PROBE.count(FIRST_LINE_OF_THE_SEARCH) == 1
    stopped = vacuity.PROBE.replace(FIRST_LINE_OF_THE_SEARCH, STOP_AT_PLAIN + FIRST_LINE_OF_THE_SEARCH)
    monkeypatch.setattr(vacuity, "PROBE", stopped)
    res, scope, findings = passing_gate(tmp_path, ["plain", "direct"])
    assert findings["direct"] == vacuity.CONTRADICTORY
    assert findings["plain"].startswith("not examined: Lean gave no answer, see raw/lean/")
    assert "from contradictory hypotheses (direct)" in res.summary and "not examined: plain" in scope


def test_a_search_out_of_time_keeps_the_verdict(tmp_path, needs_lean, monkeypatch):
    monkeypatch.setattr(vacuity, "VACUITY_BUDGET_S", SHORT_BUDGET_S)
    res, scope, findings = passing_gate(tmp_path, ["direct"])
    assert findings["direct"].startswith("not examined: hypotheses-evidence timed out")
    assert "contradictory hypotheses" not in res.summary
    assert "none found, which is no evidence that the hypotheses can hold; not examined: direct" in scope
