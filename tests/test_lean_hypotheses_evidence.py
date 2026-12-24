from __future__ import annotations

import json
import textwrap

import pytest

from leanc.backends.lean import gate as lean_gate
from leanc.backends.lean.vacuity import VacuityEvidence, parse_evidence, vacuity_source
from leanc.foundation.status import Outcome
from leanc.toolchain.lean import find_lean

from lean_support import gate, project, theorem

NONCE = "00ff00ff00ff00ff"

VAC_SPEC = textwrap.dedent(
    """\
    namespace T
    def clamp (x lo hi : Int) : Option Int := if hi < lo then none else some (max lo (min x hi))
    def vacuous : Prop := ∀ x lo hi : Int, lo ≤ x → x < lo → clamp x lo hi = none
    def honest : Prop := ∀ x lo hi : Int, lo ≤ x → x ≤ hi → clamp x lo hi = some x
    def wide : Prop := ∀ a b c d e f : Int, a ≤ b → c ≤ d → e ≤ f → a ≤ b
    def plain : Prop := ∀ n : Nat, n + 0 = n
    end T
    """
)
VAC_PROOFS = textwrap.dedent(
    """\
    import Spec
    namespace T.P
    open T
    theorem vacuous_proof : vacuous := by intro x lo hi h1 h2; omega
    theorem honest_proof : honest := by
      intro x lo hi h1 h2
      unfold clamp
      split
      · omega
      · congr 1; omega
    theorem wide_proof : wide := by intro a b c d e f h1 h2 h3; exact h1
    theorem plain_proof : plain := by intro n; omega
    end T.P
    """
)
VAC_THEOREMS = [
    {"name": name, "statement": f"T.{name}", "proof": f"T.P.{name}_proof"}
    for name in ["vacuous", "honest", "wide", "plain"]
]


@pytest.fixture
def needs_lean(needs_bwrap):
    if find_lean() is None:
        pytest.skip("Lean 4 toolchain not installed")


def _line(name: str, status: str, detail: str = "d", nonce: str = NONCE) -> str:
    return json.dumps({"leanc": nonce, "name": name, "status": status, "detail": detail})


def test_vacuity_source_imports_only_the_spec_and_embeds_the_statements():
    source = vacuity_source("Spec", NONCE, ["T.vacuous", "T.honest"])
    assert source.startswith("import Lean\nimport Spec\n")
    assert "import Proofs" not in source and "Proofs" not in source
    assert "`T.vacuous, `T.honest" in source
    assert f'"{NONCE}"' in source


def test_parse_evidence_keeps_well_formed_nonce_tagged_lines():
    stdout = "\n".join(
        [
            _line("T.vacuous", "no-small-witness"),
            _line("T.honest", "hypotheses-satisfiable", "witness x = 0"),
            "warning: unrelated diagnostic line",
            _line("T.other", "ok", nonce="deadbeefdeadbeef"),
            json.dumps({"leanc": NONCE, "name": "T.extra", "status": "ok", "detail": "d", "walked": 1}),
            "{not json",
        ]
    )
    parsed = parse_evidence(stdout, NONCE)
    assert set(parsed) == {"T.vacuous", "T.honest"}
    assert parsed["T.honest"] == {"status": "hypotheses-satisfiable", "detail": "witness x = 0"}


def test_the_evidence_probe_classifies_each_statement(tmp_path, needs_lean):
    root, spec = project(tmp_path, VAC_PROOFS, spec_lean=VAC_SPEC, theorems=VAC_THEOREMS)
    res, _ = gate(root, spec)
    assert res.outcome is Outcome.PASS, res.summary
    assert "hypotheses-evidence" in [step["step"] for step in res.details["steps"]]
    assert res.details["hypotheses_evidence"].get("note") is None
    evidence = {t["name"]: t.get("hypotheses") for t in res.details["theorems"]}
    assert evidence["vacuous"]["status"] == "no-small-witness"
    assert evidence["honest"]["status"] == "hypotheses-satisfiable" and "witness" in evidence["honest"]["detail"]
    assert evidence["wide"]["status"] == "not-analysed"
    assert evidence["plain"]["status"] == "no-hypotheses"


def test_a_vacuous_statement_still_passes_the_gate(tmp_path, needs_lean):
    root, spec = project(tmp_path, VAC_PROOFS, spec_lean=VAC_SPEC, theorems=VAC_THEOREMS)
    res, _ = gate(root, spec)
    assert res.outcome is Outcome.PASS, res.summary
    assert theorem(res, "vacuous")["proved"]


def test_a_probe_failure_is_evidence_only_and_does_not_change_the_verdict(tmp_path, needs_lean, monkeypatch):
    monkeypatch.setattr(
        lean_gate, "hypotheses_evidence", lambda *a, **k: VacuityEvidence({}, "the evidence probe did not run", None)
    )
    root, spec = project(tmp_path, VAC_PROOFS, spec_lean=VAC_SPEC, theorems=VAC_THEOREMS)
    res, _ = gate(root, spec)
    assert res.outcome is Outcome.PASS, res.summary
    assert res.details["hypotheses_evidence"]["note"] == "the evidence probe did not run"
    assert all("hypotheses" not in t for t in res.details["theorems"])
