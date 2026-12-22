from __future__ import annotations

import json
import os
import subprocess
import textwrap
from pathlib import Path

import pytest

from leanc.backends.lean import CHECKER_SOURCE
from leanc.backends.lean import gate as lean_gate
from leanc.backends.lean.checker import CHECKER_REQUEST_FILE
from leanc.backends.lean.steps import GateAbort, module_olean_path
from leanc.backends.lean.theorems import TheoremResult, settle_theorem
from leanc.foundation.status import Outcome
from leanc.toolchain.lean import find_lean

from lean_support import GOOD_PROOFS, SPEC_LEAN, THEOREMS, gate, project, theorem, unproved

SORRY_PROOFS = GOOD_PROOFS.replace("intro n; unfold double; omega", "sorry")
AXIOM_SPEC = SPEC_LEAN.replace(
    "end T", "axiom ax_one : (1 : Nat) = 1\ndef ax_stmt : Prop := ax_one = ax_one\nend T"
)
AXIOM_THEOREM = {"name": "ax", "statement": "T.ax_stmt", "proof": "T.P.ax_proof"}
AXIOM_PROOFS = GOOD_PROOFS.replace("end T.P", "theorem ax_proof : ax_stmt := rfl\nend T.P")
AXIOM_SHADOW = "theorem T.ax_one : (1 : Nat) = 1 := rfl\n"
STATEMENT_IN_PROOFS = GOOD_PROOFS.replace(
    "end T.P", "end T.P\nnamespace T\ndef extra : Prop := True\ntheorem extra_proof : extra := trivial\nend T"
)
SPEC_WITH_PROOF = SPEC_LEAN.replace("end T", "theorem four_spec_proof : four := by unfold four; decide\nend T")
OPAQUE_PROOF = GOOD_PROOFS.replace("theorem four_proof : four := by", "opaque four_proof : four := by")
INDUCTIVE_PROOF = GOOD_PROOFS.replace("end T.P", "inductive Foo : Prop\n  | mk\nend T.P")
LONG_PROOF_NAME = "p" + "x" * 140000
LONG_PROOFS = GOOD_PROOFS.replace("end T.P", f"theorem {LONG_PROOF_NAME} : four := four_proof\nend T.P")
STATEMENT_COLLECT = "  let saxs := union saxs (axiomsOf env stmt)\n"
PROOF_COLLECT = "  let axs := union axs (axiomsOf checked proof)\n"
STATEMENT_WALK = "let (saxs, smiss, _) := walk env dups stmt"
PROOF_WALK = "let (axs, miss, n) := walk checked dups proof"
NO_WALK = "(#[], #[], 0)"
LAST_IMPORT = "import Lean.Util.CollectAxioms\n"
WALKED_FIELD = "walked := n }"
PANIC_WALKED_FIELD = "walked := n + (#[] : Array Nat)[0]! }"
SORRY_HELPER_PROOFS = GOOD_PROOFS.replace(
    "theorem double_even_proof : double_even := by\n  intro n; unfold double; omega",
    "theorem helper : double_even := by sorry\ntheorem double_even_proof : double_even := helper",
)
BYSTANDER_PROOFS = "import Spec\n\nnamespace T.Bystander\ntheorem one : (1 : Nat) = 1 := rfl\nend T.Bystander\n"
BYSTANDER_MODULE = "Bystander"
BYSTANDER_THEOREM = "T.Bystander.one"
DEPENDENT_PROOFS = GOOD_PROOFS.replace("import Spec\n", "import Spec\nimport Bystander\n")
SPEC_MODULE = "Spec"
SPEC_STATEMENT = "T.four"
FORGED_MODULE = "Proofs"
CLASH_SHAPED_DIRS = [
    "environment already contains",
    "import Proofs failed, environment already contains 'T.four' from Spec",
]
NOT_A_COMPILED_MODULE = b"not a compiled module\n"
FORGED_PROOF = "T.P.double_even_proof"
FORGED_STORED_NAME = "T.P.helper"
FORGE_TIMEOUT_S = 300
STORED_ONCE = "once"
STORED_TWICE = "twice"
MISFILED_CHECK = "  unless misfiled.isEmpty do\n"
REPEATED_CHECK = "  unless repeated.isEmpty do\n"
CHECK_OFF = "  unless true do\n"
FORGE_SOURCE = textwrap.dedent(
    """\
    import Lean
    open Lean

    def main (args : List String) : IO UInt32 := do
      let [src, dst, modName, proofName, storedName, copies] := args | return 2
      let (mod, _) ← readModuleData src
      let some i := mod.constNames.findIdx? (· == proofName.toName) | return 3
      let some ci := mod.constants[i]? | return 4
      let stored := storedName.toName
      let unchecked : ConstantInfo := .thmInfo
        { name := stored, levelParams := [], type := ci.type, value := mkConst ``True.intro, all := [stored] }
      let assumed : ConstantInfo := .axiomInfo
        { name := stored, levelParams := [], type := ci.type, isUnsafe := false }
      let once : ModuleData := { mod with constants := mod.constants.set! i unchecked }
      let twice : ModuleData :=
        { once with constNames := once.constNames.push stored, constants := once.constants.push assumed }
      saveModuleData dst modName.toName (if copies == "twice" then twice else once)
      return 0
    """
)
ONE_AXIOM_SOURCE = {
    "walk-only": [(STATEMENT_COLLECT, ""), (PROOF_COLLECT, "")],
    "collect-only": [(LAST_IMPORT, LAST_IMPORT + "set_option linter.unusedVariables false\n"),
                     (STATEMENT_WALK, f"let (saxs, smiss, _) : Array Name × Array Name × Nat := {NO_WALK}"),
                     (PROOF_WALK, f"let (axs, miss, n) : Array Name × Array Name × Nat := {NO_WALK}")],
}


@pytest.fixture
def needs_lean(needs_bwrap):
    if find_lean() is None:
        pytest.skip("Lean 4 toolchain not installed")


def patched_source(replacements: list[tuple[str, str]]) -> str:
    source = CHECKER_SOURCE
    for old, new in replacements:
        assert source.count(old) == 1, old
        source = source.replace(old, new)
    return source


def axiom_theorems() -> list[dict]:
    return [*THEOREMS, AXIOM_THEOREM]


@pytest.mark.parametrize("order", [("Proofs", "Proofs2"), ("Proofs2", "Proofs")], ids=["sorry-first", "sorry-last"])
def test_duplicate_proof_copies_are_all_walked(tmp_path, needs_lean, order):
    texts = {"Proofs": SORRY_PROOFS, "Proofs2": GOOD_PROOFS}
    root, spec = project(tmp_path, {f"lean/{name}.lean": texts[name] for name in order})
    res, _ = gate(root, spec)
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    assert "sorry" in unproved(res)["double_even"]
    assert "sorryAx" in theorem(res, "double_even")["axioms"]


def test_duplicate_genuine_proofs_pass(tmp_path, needs_lean):
    root, spec = project(tmp_path, {"lean/Proofs.lean": GOOD_PROOFS, "lean/Proofs2.lean": GOOD_PROOFS})
    res, _ = gate(root, spec)
    assert res.outcome is Outcome.PASS, res.summary


def test_spec_axiom_shadowed_by_proof_theorem_is_still_reported(tmp_path, needs_lean):
    root, spec = project(
        tmp_path,
        {"lean/Proofs.lean": AXIOM_PROOFS, "lean/Proofs2.lean": AXIOM_SHADOW},
        spec_lean=AXIOM_SPEC,
        theorems=axiom_theorems(),
    )
    res, _ = gate(root, spec)
    assert res.outcome is Outcome.ERROR, res.summary
    assert "ax (T.ax_stmt): the statement itself depends on non-standard axioms" in res.summary


def test_statement_defined_only_by_proofs_is_spec_error(tmp_path, needs_lean):
    extra = {"name": "extra", "statement": "T.extra", "proof": "T.extra_proof"}
    root, spec = project(tmp_path, STATEMENT_IN_PROOFS, theorems=[*THEOREMS, extra])
    res, _ = gate(root, spec)
    assert res.outcome is Outcome.ERROR, res.summary
    assert "extra (T.extra): the statement is not defined in the Lean spec file" in res.summary


def test_proof_defined_outside_proof_files_is_unproved(tmp_path, needs_lean):
    four = {"name": "four", "statement": "T.four", "proof": "T.four_spec_proof"}
    root, spec = project(tmp_path, spec_lean=SPEC_WITH_PROOF, theorems=[*THEOREMS[:2], four])
    res, _ = gate(root, spec)
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    assert "the proof constant is not defined in a (successfully compiled) proof file" in unproved(res)["four"]


@pytest.mark.parametrize(
    "proofs,proof_name",
    [(OPAQUE_PROOF, "T.P.four_proof"), (INDUCTIVE_PROOF, "T.P.Foo"), (INDUCTIVE_PROOF, "T.P.Foo.mk")],
    ids=["opaque", "inductive", "constructor"],
)
def test_proof_of_wrong_kind_is_unproved(tmp_path, needs_lean, monkeypatch, proofs, proof_name):
    monkeypatch.setattr(lean_gate, "lean_source_violations", lambda *a, **k: [])
    four = {"name": "four", "statement": "T.four", "proof": proof_name}
    root, spec = project(tmp_path, proofs, theorems=[*THEOREMS[:2], four])
    res, _ = gate(root, spec)
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    assert "not a theorem or a safe definition (axiom/opaque/unsafe)" in unproved(res)["four"]


def test_statement_with_custom_axiom_is_spec_error(tmp_path, needs_lean):
    root, spec = project(tmp_path, AXIOM_PROOFS, spec_lean=AXIOM_SPEC, theorems=axiom_theorems())
    res, _ = gate(root, spec)
    assert res.outcome is Outcome.ERROR, res.summary
    assert "ax (T.ax_stmt): the statement itself depends on non-standard axioms" in res.summary


@pytest.mark.parametrize("variant", sorted(ONE_AXIOM_SOURCE))
def test_each_axiom_source_alone_finds_sorry(tmp_path, needs_lean, monkeypatch, variant):
    monkeypatch.setattr(lean_gate, "CHECKER_SOURCE", patched_source(ONE_AXIOM_SOURCE[variant]))
    root, spec = project(tmp_path, SORRY_PROOFS)
    res, _ = gate(root, spec)
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    assert theorem(res, "double_even")["axioms"] == ["sorryAx"]
    assert theorem(res, "four")["proved"]


@pytest.mark.parametrize("variant", sorted(ONE_AXIOM_SOURCE))
def test_each_axiom_source_alone_finds_statement_axiom(tmp_path, needs_lean, monkeypatch, variant):
    monkeypatch.setattr(lean_gate, "CHECKER_SOURCE", patched_source(ONE_AXIOM_SOURCE[variant]))
    root, spec = project(tmp_path, AXIOM_PROOFS, spec_lean=AXIOM_SPEC, theorems=axiom_theorems())
    res, _ = gate(root, spec)
    assert res.outcome is Outcome.ERROR, res.summary
    assert "the statement itself depends on non-standard axioms" in res.summary


def test_checker_panic_is_an_error(tmp_path, needs_lean, monkeypatch):
    monkeypatch.setattr(lean_gate, "CHECKER_SOURCE", patched_source([(WALKED_FIELD, PANIC_WALKED_FIELD)]))
    root, spec = project(tmp_path)
    res, _ = gate(root, spec)
    assert res.outcome is Outcome.ERROR, res.summary
    assert "the trusted Lean checker failed (terminated by signal" in res.summary


def test_long_names_reach_the_checker_through_the_request_file(tmp_path, needs_lean):
    four = {"name": "four", "statement": "T.four", "proof": f"T.P.{LONG_PROOF_NAME}"}
    root, spec = project(tmp_path, LONG_PROOFS, theorems=[*THEOREMS[:2], four])
    res, ctx = gate(root, spec)
    assert res.outcome is Outcome.PASS, res.summary
    step = next(step for step in res.details["steps"] if step["step"] == "check-theorems")
    assert step["argv"][-1] == CHECKER_REQUEST_FILE and all(len(arg) < 1000 for arg in step["argv"])
    request = json.loads((ctx.build_dir / "lean" / "check" / CHECKER_REQUEST_FILE).read_text(encoding="utf-8"))
    assert request["theorems"][2] == ["T.four", f"T.P.{LONG_PROOF_NAME}"]


def test_unknown_checker_status_is_an_error():
    with pytest.raises(GateAbort) as caught:
        settle_theorem(TheoremResult("t", "T.s", "T.p"), {"status": "proved", "axioms": []}, {})
    assert caught.value.outcome is Outcome.ERROR and "unknown status 'proved'" in caught.value.summary


def _forge(olean: Path, module: str, work: Path, stored_name: str, copies: str, constant: str = FORGED_PROOF) -> None:
    tc = find_lean()
    work.mkdir()
    (work / "Forge.lean").write_text(FORGE_SOURCE, encoding="utf-8")
    forged = work / "forged.olean"
    run = subprocess.run(
        [tc.lean, "--run", "Forge.lean", str(olean), str(forged), module, constant, stored_name, copies],
        cwd=work, env={"LEAN_PATH": tc.lib_dir, "PATH": os.environ["PATH"]},
        capture_output=True, text=True, timeout=FORGE_TIMEOUT_S, check=False,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    os.replace(forged, olean)


def _module_olean(proofs, module: str = FORGED_MODULE) -> Path:
    proof = next(proof for proof in proofs if proof.module == module)
    return proof.out_dir / module_olean_path(proof.module)


def _untouched(proofs, spec_out: Path, work: Path) -> None:
    return None


def _stored_under_another_name(proofs, spec_out: Path, work: Path) -> None:
    _forge(_module_olean(proofs), FORGED_MODULE, work / "forge", FORGED_STORED_NAME, STORED_ONCE)


def _stored_twice(proofs, spec_out: Path, work: Path) -> None:
    _forge(_module_olean(proofs), FORGED_MODULE, work / "forge", FORGED_PROOF, STORED_TWICE)


def _bystander_with_a_false_body(proofs, spec_out: Path, work: Path) -> None:
    olean = _module_olean(proofs, BYSTANDER_MODULE)
    _forge(olean, BYSTANDER_MODULE, work / "forge", BYSTANDER_THEOREM, STORED_ONCE, BYSTANDER_THEOREM)


def _spec_statement_stored_under_another_name(proofs, spec_out: Path, work: Path) -> None:
    olean = spec_out / module_olean_path(SPEC_MODULE)
    _forge(olean, SPEC_MODULE, work / "forge", FORGED_STORED_NAME, STORED_ONCE, SPEC_STATEMENT)


def _spec_statement_stored_twice(proofs, spec_out: Path, work: Path) -> None:
    olean = spec_out / module_olean_path(SPEC_MODULE)
    _forge(olean, SPEC_MODULE, work / "forge", SPEC_STATEMENT, STORED_TWICE, SPEC_STATEMENT)


def _unreadable(proofs, spec_out: Path, work: Path) -> None:
    work.joinpath("unreadable.olean").write_bytes(NOT_A_COMPILED_MODULE)
    os.replace(work / "unreadable.olean", _module_olean(proofs))


def _tamper(monkeypatch, work: Path, *, before_replay=_untouched, after_replay=_untouched) -> None:
    replay = lean_gate._LeanRun._replay_in_kernel

    def tampered_replay(self, compiled, spec_out):
        before_replay(compiled, spec_out, work)
        kept = replay(self, compiled, spec_out)
        after_replay(kept, spec_out, work)
        return kept

    monkeypatch.setattr(lean_gate._LeanRun, "_replay_in_kernel", tampered_replay)


def _forge_after_replay(monkeypatch, work: Path) -> None:
    _tamper(monkeypatch, work, after_replay=_stored_under_another_name)


def _forge_before_replay(monkeypatch, work: Path) -> None:
    _tamper(monkeypatch, work, before_replay=_stored_twice)


FORGERIES = {
    "another-name": (SORRY_HELPER_PROOFS, _forge_after_replay, "stores a constant under another name: Proofs"),
    "twice": (SORRY_PROOFS, _forge_before_replay, "stores a constant twice: Proofs"),
}


def test_constant_stored_under_another_name_is_not_proved(tmp_path, needs_lean, monkeypatch):
    _forge_after_replay(monkeypatch, tmp_path)
    root, spec = project(tmp_path, SORRY_HELPER_PROOFS)
    res, _ = gate(root, spec)
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    reasons = unproved(res)
    assert set(reasons) == {"double_even", "double_mono", "four"}
    assert all("a compiled module stores a constant under another name: Proofs" in why for why in reasons.values())


def test_stored_name_check_is_what_refuses_the_forged_module(tmp_path, needs_lean, monkeypatch):
    _forge_after_replay(monkeypatch, tmp_path)
    monkeypatch.setattr(lean_gate, "CHECKER_SOURCE", patched_source([(MISFILED_CHECK, CHECK_OFF)]))
    root, spec = project(tmp_path, SORRY_HELPER_PROOFS)
    res, _ = gate(root, spec)
    assert res.outcome is Outcome.PASS, res.summary
    assert theorem(res, "double_even")["axioms"] == []


def test_constant_stored_twice_in_one_module_is_not_proved(tmp_path, needs_lean, monkeypatch):
    _forge_before_replay(monkeypatch, tmp_path)
    root, spec = project(tmp_path, SORRY_PROOFS)
    res, _ = gate(root, spec)
    assert res.details["replay"]["modules"] == {"Proofs": "ok"}
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    reasons = unproved(res)
    assert set(reasons) == {"double_even", "double_mono", "four"}
    assert all("a compiled module stores a constant twice: Proofs" in why for why in reasons.values())


def test_stored_once_check_is_what_refuses_the_forged_module(tmp_path, needs_lean, monkeypatch):
    _forge_before_replay(monkeypatch, tmp_path)
    monkeypatch.setattr(lean_gate, "CHECKER_SOURCE", patched_source([(REPEATED_CHECK, CHECK_OFF)]))
    root, spec = project(tmp_path, SORRY_PROOFS)
    res, _ = gate(root, spec)
    assert res.details["replay"]["modules"] == {"Proofs": "ok"}
    assert res.outcome is Outcome.PASS, res.summary
    assert theorem(res, "double_even")["axioms"] == []


@pytest.mark.parametrize("forgery", sorted(FORGERIES))
def test_forged_later_proof_module_is_not_proved(tmp_path, needs_lean, monkeypatch, forgery):
    proofs, forge, refusal = FORGERIES[forgery]
    forge(monkeypatch, tmp_path)
    root, spec = project(tmp_path, {"lean/Bystander.lean": BYSTANDER_PROOFS, "lean/Proofs.lean": proofs})
    res, _ = gate(root, spec)
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    reasons = unproved(res)
    assert set(reasons) == {"double_even", "double_mono", "four"}
    assert all(refusal in why for why in reasons.values())


def test_unreadable_compiled_module_is_a_checker_error(tmp_path, needs_lean, monkeypatch):
    _tamper(monkeypatch, tmp_path, after_replay=_unreadable)
    root, spec = project(tmp_path)
    res, _ = gate(root, spec)
    assert res.outcome is Outcome.ERROR, res.summary
    assert "the trusted Lean checker failed (exit code 1" in res.summary
    assert "the modules could not be loaded" in res.summary


@pytest.mark.parametrize("directory", CLASH_SHAPED_DIRS, ids=["phrase", "whole-message"])
def test_unreadable_module_under_a_directory_named_like_a_name_clash_is_a_checker_error(
    tmp_path, needs_lean, monkeypatch, directory
):
    _tamper(monkeypatch, tmp_path, after_replay=_unreadable)
    root, spec = project(tmp_path / directory)
    res, _ = gate(root, spec)
    assert res.outcome is Outcome.ERROR, res.summary
    assert "the modules could not be loaded: failed to read file" in res.summary


def test_proof_module_importing_a_replay_rejected_module_is_not_proved(tmp_path, needs_lean, monkeypatch):
    _tamper(monkeypatch, tmp_path, before_replay=_bystander_with_a_false_body)
    root, spec = project(tmp_path, {"lean/Bystander.lean": BYSTANDER_PROOFS, "lean/Proofs.lean": DEPENDENT_PROOFS})
    res, _ = gate(root, spec)
    assert res.details["replay"]["modules"] == {"Bystander": "rejected", "Proofs": "ok"}
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    reasons = unproved(res)
    assert set(reasons) == {"double_even", "double_mono", "four"}
    assert all("the proof modules cannot be imported together: unknown module prefix" in why for why in reasons.values())
    assert any(failure.property_id == "kernel-replay" for failure in res.failures)


def test_replay_rejected_module_nobody_imports_is_reported_and_left_out(tmp_path, needs_lean, monkeypatch):
    _tamper(monkeypatch, tmp_path, before_replay=_bystander_with_a_false_body)
    root, spec = project(tmp_path, {"lean/Bystander.lean": BYSTANDER_PROOFS, "lean/Proofs.lean": GOOD_PROOFS})
    res, ctx = gate(root, spec)
    assert res.details["replay"]["modules"] == {"Bystander": "rejected", "Proofs": "ok"}
    assert [failure.property_id for failure in res.failures] == ["kernel-replay"]
    request = json.loads((ctx.build_dir / "lean" / "check" / CHECKER_REQUEST_FILE).read_text(encoding="utf-8"))
    assert request["proofs"] == ["Proofs"]
    assert res.outcome is Outcome.PASS, res.summary


@pytest.mark.parametrize(
    "forge,refusal",
    [
        (_spec_statement_stored_under_another_name, "stores a constant under another name: Spec"),
        (_spec_statement_stored_twice, "stores a constant twice: Spec"),
    ],
    ids=["another-name", "twice"],
)
def test_forged_spec_module_is_not_proved(tmp_path, needs_lean, monkeypatch, forge, refusal):
    _tamper(monkeypatch, tmp_path, after_replay=forge)
    root, spec = project(tmp_path)
    res, _ = gate(root, spec)
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    reasons = unproved(res)
    assert set(reasons) == {"double_even", "double_mono", "four"}
    assert all(refusal in why for why in reasons.values())
