from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from leanc.backends.lean import gate as lean_gate
from leanc.backends.lean.steps import StepRunner, module_olean_path
from leanc.foundation.status import Outcome
from leanc.rules.lean_rules import lean_source_violations
from leanc.toolchain.lean import find_lean

from lean_support import (
    FRESH_REPLAY_OFF,
    NEVER,
    NEVER_SPEC,
    forge_olean,
    gate,
    make_spec,
    module_olean,
    patched_source,
    project,
    tamper,
    theorem,
    unproved,
    without_second_kernel,
)

REFUSED_BY_THE_FRESH_REPLAY = "the kernel refuses a declaration of the compiled modules: while replaying declaration"
SIDECAR_SUFFIX = ".server"
EDIT_A_RECORD = textwrap.dedent(
    """\
    import Lean
    open Lean

    def edited : ConstantInfo → ConstantInfo
      | .axiomInfo v => .quotInfo { toConstantVal := v.toConstantVal, kind := .type }
      | .inductInfo v => .inductInfo { v with numParams := 1, numIndices := 0 }
      | .thmInfo v =>
        let member := mkApp2 (mkConst `T.A.Second.mk) (mkConst ``True) (mkConst ``True.intro)
        .thmInfo { v with value := .proj `T.A.Second 0 member }
      | ci => ci

    def main (args : List String) : IO UInt32 := do
      let [src, dst, modName, constant] := args | return 2
      let (mod, _) ← readModuleData src
      let constants := mod.constants.map fun ci => if ci.name == constant.toName then edited ci else ci
      saveModuleData dst modName.toName { mod with constants }
      return 0
    """
)
FALSE_AXIOM = "axiom T.A.assumed : False\n"
FROM_THE_AXIOM = "theorem T.P.never_proof : T.never := T.A.assumed\n"
MUTUAL_FAMILIES = textwrap.dedent(
    """\
    mutual
    inductive T.A.First : Prop → Prop | mk (p : Prop) (h : p) : T.A.First False
    inductive T.A.Second : Prop → Prop | mk (p : Prop) (h : p) : T.A.Second False
    end
    """
)
QUOT_RECORD = ({"lean/A.lean": FALSE_AXIOM, "lean/B.lean": f"import Spec\nimport A\n{FROM_THE_AXIOM}"}, [("A", "T.A.assumed")])
PARAMETER_COUNT = (
    {
        "lean/A.lean": MUTUAL_FAMILIES,
        "lean/B.lean": f"import Spec\nimport A\n{FALSE_AXIOM}{FROM_THE_AXIOM}",
    },
    [("A", "T.A.Second"), ("B", "T.P.never_proof")],
)
REJECTED_BODY = "unsafe def loop : False := loop\n#guard_msgs(drop error) in\ndef lemma : False := loop\n"
PUBLISHED_ROUTES = {
    "lean4-17089": (
        "module\nset_option linter.defProp false\npublic unsafe def ubad : Nat := ubad\n"
        "#guard_msgs(drop error) in\n@[expose] public def mk2._boxed : Nat := ubad\n",
        {"LEAN_IMPORT", "LEAN_UNSAFE", "LEAN_METAPROGRAM", "LEAN_ATTRIBUTE"},
    ),
    "lean4-17303": ("import Lean\nrun_meta Lean.setEnv (← Lean.getEnv)\n", {"LEAN_IMPORT", "LEAN_METAPROGRAM"}),
    "lean4-16730-16734": (
        'import Lean\nelab "forge" : command => pure ()\nrun_cmd pure ()\n', {"LEAN_IMPORT", "LEAN_METAPROGRAM"}
    ),
    "lean4-15704": ("prelude\ndef outParam (a : Sort u) : Sort u := a\n", {"LEAN_IMPORT"}),
}


@pytest.fixture
def needs_lean(needs_bwrap):
    if find_lean() is None:
        pytest.skip("Lean 4 toolchain not installed")


def _forged_gate(tmp_path: Path, monkeypatch, forgery):
    proofs, edits = forgery

    def edit(compiled, spec_out: Path, work: Path) -> None:
        for module, constant in edits:
            forge_olean(module_olean(compiled, module), work / f"forge-{module}", EDIT_A_RECORD, module, constant)

    monkeypatch.setattr(lean_gate, "lean_source_violations", lambda *a, **k: [])
    tamper(monkeypatch, tmp_path, before_replay=edit)
    root, spec = project(tmp_path, proofs, spec_lean=NEVER_SPEC, theorems=NEVER)
    return gate(root, spec)[0]


@pytest.mark.parametrize("route", sorted(PUBLISHED_ROUTES))
def test_the_policy_refuses_the_words_of_a_published_route(route):
    text, rules = PUBLISHED_ROUTES[route]
    assert {violation.rule for violation in lean_source_violations(make_spec(), "lean/Proofs.lean", text)} == rules


@pytest.mark.parametrize("forgery", [QUOT_RECORD, PARAMETER_COUNT], ids=["quot-record", "parameter-count"])
def test_records_that_leanchecker_never_compares_prove_nothing(tmp_path, needs_lean, monkeypatch, forgery):
    without_second_kernel(monkeypatch)
    res = _forged_gate(tmp_path, monkeypatch, forgery)
    assert res.details["replay"]["modules"] == {"A": "ok", "B": "ok"}
    assert res.outcome is Outcome.INCONCLUSIVE and REFUSED_BY_THE_FRESH_REPLAY in unproved(res)["never"]


@pytest.mark.parametrize(
    "forgery,outcome",
    [(QUOT_RECORD, Outcome.ERROR), (PARAMETER_COUNT, Outcome.PASS)],
    ids=["quot-record", "parameter-count-is-declined"],
)
def test_the_second_kernel_does_not_replace_the_fresh_replay(tmp_path, needs_lean, monkeypatch, forgery, outcome):
    monkeypatch.setattr(lean_gate, "CHECKER_SOURCE", patched_source([FRESH_REPLAY_OFF]))
    res = _forged_gate(tmp_path, monkeypatch, forgery)
    assert res.outcome is outcome, res.summary
    declined = "con-ron gave no verdict, exit code 2" in str(res.details["second_kernel"]["not_rechecked"])
    assert declined is (outcome is Outcome.PASS)


def test_a_body_the_kernel_refused_in_the_approved_spec_proves_nothing(tmp_path, needs_lean, monkeypatch):
    without_second_kernel(monkeypatch)
    spec_lean = NEVER_SPEC.replace("end T", f"{REJECTED_BODY}end T")
    root, spec = project(
        tmp_path, "import Spec\ntheorem T.P.never_proof : T.never := T.lemma\n", spec_lean=spec_lean, theorems=NEVER
    )
    res, _ = gate(root, spec)
    assert res.outcome is not Outcome.PASS and not theorem(res, "never")["proved"], res.summary


@pytest.mark.parametrize("module,step", [("Spec", "compile-spec"), ("Proofs", "compile-lean/Proofs.lean")])
def test_a_file_planted_next_to_a_compiled_module_is_an_error(tmp_path, needs_lean, monkeypatch, module, step):
    run = StepRunner.run

    def run_and_plant(self, what, argv, *, rw, **options):
        done = run(self, what, argv, rw=rw, **options)
        if what == step:
            Path(rw[0], module_olean_path(module) + SIDECAR_SUFFIX).write_bytes(b"planted")
        return done

    monkeypatch.setattr(StepRunner, "run", run_and_plant)
    root, spec = project(tmp_path)
    res, _ = gate(root, spec)
    assert res.outcome is Outcome.ERROR, res.summary
    assert "unexpected files were written while compiling" in res.summary and f"{module}.olean.server" in res.summary
    assert [found.rule_id for found in res.diagnostics] == ["planted-output"]
