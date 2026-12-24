from __future__ import annotations

import dataclasses
import re
import textwrap
import time
from pathlib import Path

import pytest

from leanc.backends.lean import gate as lean_gate
from leanc.backends.lean.second_kernel import EXPORT_FILE, check_records, second_opinion
from leanc.backends.lean.steps import StepRunner
from leanc.backends.lean.theorems import KERNEL_DISAGREEMENT_RULE
from leanc.foundation.status import Outcome
from leanc.pipeline import doctor
from leanc.toolchain.lean import find_lean

from lean_support import (
    FRESH_REPLAY_OFF,
    GOOD_PROOFS,
    NEVER,
    NEVER_SPEC,
    SWAP_RECURSOR_RULES,
    SWITCH,
    forge_olean,
    gate,
    patched_source,
    project,
    theorem,
    without_second_kernel,
)

RECHECKED = "each proof and every declaration under it re-checked by con-ron"
NOT_RECHECKED = "NOT re-checked by a second kernel"
DISAGREEMENT = "the two kernels disagree: con-ron rejects what Lean's kernel accepted"
FALSE_LEMMA_SPEC = NEVER_SPEC.replace("end T", "theorem lemma : False := sorry\nend T")
FALSE_LEMMA_PROOFS = "import Spec\ntheorem T.P.never_proof : T.never := T.lemma\n"
FALSE_SWITCH_SPEC = (
    f"namespace T\n{SWITCH}def never : Prop := Switch.rec (motive := fun _ => Prop) False True Switch.on\nend T\n"
)
TRIVIAL_PROOFS = "import Spec\ntheorem T.P.never_proof : T.never := trivial\n"
UNFLAGGED = "false"
REPLACE_A_BODY = textwrap.dedent(
    """\
    import Lean
    open Lean

    def main (args : List String) : IO UInt32 := do
      let [src, dst, modName, name] := args | return 2
      let (mod, _) ← readModuleData src
      let constants := mod.constants.map fun ci => match ci with
        | .thmInfo v => if v.name == name.toName then .thmInfo { v with value := mkConst ``True.intro } else ci
        | .defnInfo v => if v.name == name.toName then .defnInfo { v with value := mkConst ``True } else ci
        | _ => ci
      saveModuleData dst modName.toName { mod with constants }
      return 0
    """
)
FORGED_SPECS = {
    "false-lemma": (FALSE_LEMMA_SPEC, FALSE_LEMMA_PROOFS, REPLACE_A_BODY, ["T.lemma"]),
    "swapped-recursor": (FALSE_SWITCH_SPEC, TRIVIAL_PROOFS, SWAP_RECURSOR_RULES, ["T.Switch.rec", UNFLAGGED]),
}
SHAPES_SPEC = textwrap.dedent(
    """\
    namespace T
    inductive Tree where | node : List Tree → Tree
    mutual
    inductive Odd : Nat → Prop | step : Even n → Odd (n + 1)
    inductive Even : Nat → Prop | zero : Even 0 | step : Odd n → Even (n + 1)
    end
    structure Point where
      x : Nat
      y : Nat
    def ack : Nat → Nat → Nat
      | 0, n => n + 1
      | m + 1, 0 => ack m 1
      | m + 1, n + 1 => ack m (ack (m + 1) n)
    termination_by m n => (m, n)
    def big : Prop := 123456789012345678901234567890 % 97 = 123456789012345678901234567890 % 97 ∧ Nat.gcd 123456789012 987654321098 = 2
    def text : Prop := ("ab" ++ "cd").length = 4 ∧ "abc" ≠ "abd"
    def even : Prop := Even 4
    def small_ack : Prop := ack 1 1 = 3
    def bits : Prop := ∀ (x y : BitVec 32) (z : UInt32), x &&& y = y &&& x ∧ z ^^^ z = 0
    def table : Prop := ∀ x : Fin 60, x.val * 2 < 120
    def push : Prop := ∀ (xs : Array Int) (i : Nat) (h : i < xs.size), (xs.push 0)[i]'(by simp; omega) = xs[i]
    def choice : Prop := ∀ p : Prop, p ∨ ¬p
    def eta : Prop := ∀ p : Point, p = ⟨p.x, p.y⟩
    def nested : Prop := ∀ t : Tree, ∃ ts, t = .node ts
    end T
    """
)
SHAPES_PROOFS = textwrap.dedent(
    """\
    import Spec
    namespace T.P
    theorem big : T.big := ⟨rfl, by decide⟩
    theorem text : T.text := by unfold T.text; decide
    theorem even : T.even := .step (.step (.step (.step .zero)))
    theorem small_ack : T.small_ack := by simp [T.small_ack, T.ack]
    theorem bits : T.bits := fun x y z => ⟨BitVec.and_comm x y, by simp⟩
    theorem table : T.table := by unfold T.table; decide
    theorem push : T.push := fun xs i h => by simp [Array.getElem_push, h]
    theorem choice : T.choice := fun p => Classical.em p
    theorem eta : T.eta := fun _ => rfl
    theorem nested : T.nested := fun t => by cases t with | node ts => exact ⟨ts, rfl⟩
    end T.P
    """
)
SHAPES = ["big", "text", "even", "small_ack", "bits", "table", "push", "choice", "eta", "nested"]
CODE_AT_LOAD_TIME = GOOD_PROOFS.replace("import Spec\n", "import Spec\nimport Lean\n", 1) + textwrap.dedent(
    """\
    open Lean
    initialize IO.println "LOADED-BY-INITIALIZE"
    @[init] def loadedByInitAttribute : IO Unit := IO.println "LOADED-BY-INIT-ATTRIBUTE"
    """
)
EXPORT = [
    b'{"in":1,"str":{"pre":0,"str":"T"}}\n',
    b'{"in":2,"str":{"pre":1,"str":"s"}}\n',
    b'{"ie":0,"sort":0}\n',
    b'{"in":3,"num":{"i":7,"pre":1}}\n',
    b'{"in":4,"str":{"pre":1,"str":"p"}}\n',
    b'{"const":{"name":2,"us":[]},"ie":1}\n',
    b'{"ie":2,"strVal":"\\"ie\\":\\"in\\":"}\n',
]


@pytest.fixture
def needs_lean(needs_bwrap):
    if find_lean() is None:
        pytest.skip("Lean 4 toolchain not installed")


def steps(res) -> list[str]:
    return [step["step"] for step in res.details["steps"]]


def scope(res) -> str:
    (text,) = res.details["assumptions"]
    return text


def exported(ctx) -> Path:
    return ctx.build_dir / "lean" / "recheck" / EXPORT_FILE


def with_programs(monkeypatch, **programs: str | None) -> None:
    toolchain = dataclasses.replace(find_lean(), **programs)
    monkeypatch.setattr(lean_gate, "find_lean", lambda: toolchain)


def forge_the_spec_before_the_proofs(monkeypatch, work: Path, source: str, arguments: list[str]) -> None:
    compile_spec = lean_gate._LeanRun._compile_spec

    def compile_and_forge(self) -> Path:
        spec_out = compile_spec(self)
        forge_olean(spec_out / "Spec.olean", work / "forge", source, "Spec", *arguments)
        return spec_out

    monkeypatch.setattr(lean_gate._LeanRun, "_compile_spec", compile_and_forge)


def forged_gate(tmp_path: Path, monkeypatch, forgery: str):
    spec_lean, proofs, source, arguments = FORGED_SPECS[forgery]
    forge_the_spec_before_the_proofs(monkeypatch, tmp_path, source, arguments)
    root, spec = project(tmp_path, proofs, spec_lean=spec_lean, theorems=NEVER)
    return gate(root, spec)[0]


def passes_without_a_second_opinion(tmp_path: Path, reason: str) -> None:
    root, spec = project(tmp_path)
    res, ctx = gate(root, spec)
    assert res.outcome is Outcome.PASS, res.summary
    assert reason in res.details["second_kernel"]["not_rechecked"]
    assert NOT_RECHECKED in scope(res) and reason in scope(res) and RECHECKED not in scope(res)
    assert not exported(ctx).exists()


def test_a_pass_says_that_the_second_kernel_accepts_the_proofs(tmp_path, needs_lean, monkeypatch):
    environments = {}
    environment = StepRunner._environment

    def recorded_environment(self, lean_path, extra_env):
        environments[len(self.steps)] = extra_env
        return environment(self, lean_path, extra_env)

    monkeypatch.setattr(StepRunner, "_environment", recorded_environment)
    root, spec = project(tmp_path)
    res, ctx = gate(root, spec)
    assert res.outcome is Outcome.PASS, res.summary
    assert steps(res)[-4:] == ["check-theorems", "leanexport", "con-ron", "hypotheses-evidence"]
    assert environments[steps(res).index("leanexport")] == {"LEAN_ABORT_ON_PANIC": "1"}
    assert res.details["second_kernel"] == {"kernel": "con-ron", "rejection": None, "not_rechecked": None}
    assert RECHECKED in scope(res) and NOT_RECHECKED not in scope(res)
    assert not exported(ctx).exists()


def test_the_second_kernel_accepts_honest_proofs_of_every_shape(tmp_path, needs_lean):
    theorems = [{"name": name, "statement": f"T.{name}", "proof": f"T.P.{name}"} for name in SHAPES]
    root, spec = project(tmp_path, SHAPES_PROOFS, spec_lean=SHAPES_SPEC, theorems=theorems)
    res, _ = gate(root, spec)
    assert res.outcome is Outcome.PASS, res.summary
    assert theorem(res, "choice")["axioms"] == ["Classical.choice", "Quot.sound", "propext"]
    assert RECHECKED in scope(res)


@pytest.mark.parametrize("forgery", sorted(FORGED_SPECS))
def test_a_false_statement_through_a_forged_spec_module_is_not_proved(tmp_path, needs_lean, monkeypatch, forgery):
    without_second_kernel(monkeypatch)
    res = forged_gate(tmp_path, monkeypatch, forgery)
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    assert "the kernel refuses a declaration of the compiled modules" in theorem(res, "never")["reason"]


@pytest.mark.parametrize("forgery", sorted(FORGED_SPECS))
def test_the_second_kernel_alone_refuses_the_forged_spec_module(tmp_path, needs_lean, monkeypatch, forgery):
    monkeypatch.setattr(lean_gate, "CHECKER_SOURCE", patched_source([FRESH_REPLAY_OFF]))
    res = forged_gate(tmp_path, monkeypatch, forgery)
    assert res.outcome is Outcome.ERROR, res.summary
    assert DISAGREEMENT in res.summary and "type mismatch in theorem" in res.summary
    assert [found.rule_id for found in res.diagnostics] == [KERNEL_DISAGREEMENT_RULE]
    assert not theorem(res, "never")["proved"]


@pytest.mark.parametrize("forgery", sorted(FORGED_SPECS))
def test_no_other_check_refuses_the_forged_spec_module(tmp_path, needs_lean, monkeypatch, forgery):
    monkeypatch.setattr(lean_gate, "CHECKER_SOURCE", patched_source([FRESH_REPLAY_OFF]))
    without_second_kernel(monkeypatch)
    res = forged_gate(tmp_path, monkeypatch, forgery)
    assert res.outcome is Outcome.PASS, res.summary


def test_a_forged_statement_that_type_checks_is_not_detected(tmp_path, needs_lean, monkeypatch):
    forge_the_spec_before_the_proofs(monkeypatch, tmp_path, REPLACE_A_BODY, ["T.never"])
    root, spec = project(tmp_path, TRIVIAL_PROOFS, spec_lean=NEVER_SPEC, theorems=NEVER)
    res, _ = gate(root, spec)
    assert res.outcome is Outcome.PASS and RECHECKED in scope(res), res.summary


def test_the_second_kernel_compares_the_proof_with_the_approved_statement(tmp_path, needs_lean, monkeypatch):
    def believe(theorem, report, failed_files):
        assert "the kernel rejected the proof for the approved statement" in report["detail"]
        theorem.proved = True

    monkeypatch.setattr(lean_gate, "settle_theorem", believe)
    root, spec = project(
        tmp_path, theorems=[{"name": "four", "statement": "T.four", "proof": "T.P.double_even_proof"}]
    )
    res, _ = gate(root, spec)
    assert res.outcome is Outcome.ERROR, res.summary
    assert DISAGREEMENT in res.summary and re.search(r"theorem leanc_check_[0-9a-f]{16}_0\b", res.summary), res.summary


def test_the_exporter_runs_no_code_of_the_proof_modules(tmp_path, needs_lean, monkeypatch):
    monkeypatch.setattr(lean_gate, "lean_source_violations", lambda *a, **k: [])
    monkeypatch.setattr(Path, "unlink", lambda self, missing_ok=False: None)
    root, spec = project(tmp_path, CODE_AT_LOAD_TIME)
    res, ctx = gate(root, spec)
    assert res.outcome is Outcome.PASS and RECHECKED in scope(res), res.summary
    assert b"LOADED-BY" not in exported(ctx).read_bytes()


@pytest.mark.parametrize(
    "programs,reason",
    [
        ({"second_kernel": None}, "the Lean toolchain has no leanexport or no con-ron"),
        ({"exporter": None}, "the Lean toolchain has no leanexport or no con-ron"),
        ({"exporter": "/bin/false"}, "leanexport failed, exit code 1"),
        ({"exporter": "/bin/true"}, "the output of leanexport cannot be used: T.double_even is not in it"),
        ({"exporter": "/bin/echo"}, "the output of leanexport cannot be used: T.double_even is not in it"),
        ({"second_kernel": "/bin/ls"}, "con-ron gave no verdict, exit code 2"),
    ],
    ids=["no-kernel", "no-exporter", "failed-export", "empty-export", "no-export-format", "declined"],
)
def test_proofs_that_could_not_be_rechecked_still_pass_and_the_scope_says_so(
    tmp_path, needs_lean, monkeypatch, programs, reason
):
    with_programs(monkeypatch, **programs)
    passes_without_a_second_opinion(tmp_path, reason)


@pytest.mark.parametrize(
    "seconds,reason",
    [(0.0, "exhausted before leanexport"), (0.1, "leanexport timed out")],
    ids=["no-time-left", "too-little-time"],
)
def test_a_second_kernel_without_enough_time_does_not_block_the_pass(tmp_path, needs_lean, monkeypatch, seconds, reason):
    def short_of_time(runner, *arguments):
        runner.deadline = time.monotonic() + seconds
        return second_opinion(runner, *arguments)

    monkeypatch.setattr(lean_gate, "second_opinion", short_of_time)
    passes_without_a_second_opinion(tmp_path, reason)


def test_a_rejection_blocks_the_pass(tmp_path, needs_lean, monkeypatch):
    with_programs(monkeypatch, second_kernel="/bin/false")
    root, spec = project(tmp_path)
    res, ctx = gate(root, spec)
    assert res.outcome is Outcome.ERROR and DISAGREEMENT in res.summary and exported(ctx).exists()
    assert steps(res)[-1] == "con-ron"
    assert not any(t["proved"] for t in res.details["theorems"]) and "assumptions" not in res.details


def test_a_run_that_does_not_pass_asks_no_second_kernel(tmp_path, needs_lean):
    root, spec = project(tmp_path, GOOD_PROOFS.replace("intro n; unfold double; omega", "sorry"))
    res, _ = gate(root, spec)
    assert res.outcome is Outcome.INCONCLUSIVE and "leanexport" not in steps(res)


def test_the_check_theorems_follow_the_last_numbers_of_the_export():
    assert check_records(EXPORT, [("T.s", "T.p"), ("T.s", "T.s")], "0f") == [
        {"in": 5, "str": {"pre": 0, "str": "leanc_check_0f_0"}},
        {"ie": 3, "const": {"name": 2, "us": []}},
        {"ie": 4, "const": {"name": 4, "us": []}},
        {"thm": {"name": 5, "levelParams": [], "type": 3, "value": 4, "all": [5]}},
        {"in": 6, "str": {"pre": 0, "str": "leanc_check_0f_1"}},
        {"ie": 5, "const": {"name": 2, "us": []}},
        {"ie": 6, "const": {"name": 2, "us": []}},
        {"thm": {"name": 6, "levelParams": [], "type": 5, "value": 6, "all": [6]}},
    ]


@pytest.mark.parametrize(
    "export,problem",
    [(EXPORT[:2], "T.p is not in it"), ([], "T.s is not in it"), ([*EXPORT, b'{"in":'], "Expecting value")],
    ids=["missing-proof", "empty", "cut-off"],
)
def test_an_export_without_the_names_is_an_error(export, problem):
    with pytest.raises(ValueError, match=problem):
        check_records(export, [("T.s", "T.p")], "0f")


def test_doctor_names_a_missing_second_kernel(monkeypatch):
    toolchain = find_lean()
    if toolchain is None:
        pytest.skip("Lean 4 toolchain not installed")
    assert "; second kernel ok" in doctor._lean_check().detail
    monkeypatch.setattr(doctor, "find_lean", lambda: dataclasses.replace(toolchain, second_kernel=None))
    check = doctor._lean_check()
    assert check.ok and "no second kernel re-checks proofs" in check.detail
