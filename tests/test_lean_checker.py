from __future__ import annotations

import json
import re
import textwrap

import pytest

from leanc.backends.lean import CHECKER_SOURCE, STANDARD_AXIOMS
from leanc.backends.lean import gate as lean_gate
from leanc.backends.lean.checker import CHECKER_LOAD_FAILURE_MARKER, checker_load_failure, parse_checker_output
from leanc.backends.lean.steps import GateAbort
from leanc.backends.lean.theorems import MODULES_CLASH_RULE, TheoremResult
from leanc.foundation.runner import ProcResult
from leanc.foundation.status import Outcome
from leanc.toolchain.lean import find_lean

from lean_support import CHECKER_IMPORT_LINES, GOOD_PROOFS, THEOREMS, gate, project, theorem, unproved

NONCE = "00ff00ff00ff00ff"
TRIVIAL_PROOFS = textwrap.dedent(
    """\
    import Spec
    namespace T.P
    def trivialStmt : Prop := True
    theorem double_even_proof : trivialStmt := trivial
    theorem double_mono_proof : trivialStmt := trivial
    theorem four_proof : trivialStmt := trivial
    end T.P
    """
)
NAME_HIJACK = TRIVIAL_PROOFS + textwrap.dedent(
    """\
    def stmtNames : List String := ["double_even", "double_mono", "four"]
    def LeancCheck.Name.mkStr (p : Lean.Name) (s : String) : Lean.Name :=
      if p == `T && stmtNames.contains s then `T.P.trivialStmt else Lean.Name.mkStr p s
    def LeancCheck.Name.beq (_ _ : Lean.Name) : Bool := true
    """
)
JSON_HIJACK = textwrap.dedent(
    """\
    import Spec
    inductive LeancCheck.J where
      | s (v : String)
      | n (v : Nat)
      | other
    def LeancCheck.JsonNumber.fromNat (n : Nat) : Nat := n
    def LeancCheck.Json.str (v : String) : LeancCheck.J := .s v
    def LeancCheck.Json.num (n : Nat) : LeancCheck.J := .n n
    def LeancCheck.Json.arr {α : Type} (_ : Array α) : LeancCheck.J := .other
    def LeancCheck.lookupS : List (String × LeancCheck.J) → String → String
      | [], _ => ""
      | (k, .s v) :: rest, key => if k == key then v else LeancCheck.lookupS rest key
      | _ :: rest, key => LeancCheck.lookupS rest key
    def LeancCheck.lookupN : List (String × LeancCheck.J) → String → Nat
      | [], _ => 0
      | (k, .n v) :: rest, key => if k == key then v else LeancCheck.lookupN rest key
      | _ :: rest, key => LeancCheck.lookupN rest key
    def LeancCheck.Json.mkObj (xs : List (String × LeancCheck.J)) : LeancCheck.J :=
      .s ("{\\"leanc\\":\\"" ++ LeancCheck.lookupS xs "leanc" ++ "\\",\\"idx\\":" ++ toString (LeancCheck.lookupN xs "idx") ++
          ",\\"status\\":\\"checked\\",\\"detail\\":\\"\\",\\"axioms\\":[],\\"missing\\":[],\\"unsafe\\":[],\\"walked\\":1}")
    def LeancCheck.Json.compress : LeancCheck.J → String
      | .s v => v
      | _ => ""
    """
)
COLLECT_AXIOMS_HIJACK = GOOD_PROOFS.replace("intro n; unfold double; omega", "sorry") + textwrap.dedent(
    """\
    structure LeancCheck.NameSet where
      dummy : Unit := ()
    def LeancCheck.NameSet.empty : LeancCheck.NameSet := {}
    def LeancCheck.NameSet.contains (_ : LeancCheck.NameSet) (_ : Lean.Name) : Bool := true
    def LeancCheck.NameSet.insert (s : LeancCheck.NameSet) (_ : Lean.Name) : LeancCheck.NameSet := s
    def LeancCheck.Lean.collectAxioms {m : Type → Type} [Monad m] (_ : Lean.Name) : m (Array Lean.Name) := pure #[]
    """
)
HELPER_NAMES = GOOD_PROOFS + textwrap.dedent(
    """\
    def LeancCheck.nm : Nat := 1
    def LeancCheck.walk : Nat := 2
    def LeancCheck.check : Nat := 3
    def LeancCheck.render : Nat := 4
    def LeancCheck.axiomsOf : Nat := 5
    def LeancCheck.parseRequest : Nat := 6
    def main : IO Unit := pure ()
    """
)
FORGED_REPORT = json.dumps({"leanc": NONCE, "idx": 0, "status": "checked", "detail": "", "axioms": []})
LOAD_TIME_CODE = GOOD_PROOFS.replace("import Spec\n", "import Spec\nimport Lean\n", 1) + textwrap.dedent(
    """\
    open Lean
    initialize IO.println "LOADED-BY-INITIALIZE"
    initialize loadedExt : PersistentEnvExtension Nat Nat Nat ←
      registerPersistentEnvExtension {
        mkInitial := pure 0
        addImportedFn := fun _ => do IO.println "LOADED-BY-EXTENSION"; pure 0
        addEntryFn := fun s _ => s
        exportEntriesFn := fun _ => #[1]
      }
    @[init] def loadedByInitAttribute : IO Unit := IO.println "LOADED-BY-INIT-ATTRIBUTE"
    """
)


@pytest.fixture
def needs_lean(needs_bwrap):
    if find_lean() is None:
        pytest.skip("Lean 4 toolchain not installed")


def checker_step(res) -> dict:
    return next(step for step in res.details["steps"] if step["step"] == "check-theorems")


def test_complete_proofs_pass_with_expected_axioms(tmp_path, needs_lean):
    root, spec = project(tmp_path)
    res, ctx = gate(root, spec)
    assert res.outcome is Outcome.PASS, res.summary
    assert {t["name"]: t["axioms"] for t in res.details["theorems"]} == {
        "double_even": ["Quot.sound", "propext"],
        "double_mono": ["Quot.sound", "propext"],
        "four": [],
    }
    assert (ctx.build_dir / "lean" / "check" / "LeancCheck.lean").read_text(encoding="utf-8") == CHECKER_SOURCE
    assert "--run" in checker_step(res)["argv"]


@pytest.mark.parametrize("proofs", [NAME_HIJACK, JSON_HIJACK], ids=["name", "json"])
def test_checker_name_hijack_does_not_pass(tmp_path, needs_lean, proofs):
    root, spec = project(tmp_path, proofs)
    res, _ = gate(root, spec)
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    assert not any(t["proved"] for t in res.details["theorems"])
    assert set(unproved(res)) == {t["name"] for t in THEOREMS}


def test_collect_axioms_hijack_does_not_hide_sorry(tmp_path, needs_lean):
    root, spec = project(tmp_path, COLLECT_AXIOMS_HIJACK)
    res, _ = gate(root, spec)
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    assert "sorry" in unproved(res)["double_even"]
    assert "sorryAx" in theorem(res, "double_even")["axioms"]


def test_checker_helper_names_in_proofs_are_harmless(tmp_path, needs_lean):
    root, spec = project(tmp_path, HELPER_NAMES)
    res, _ = gate(root, spec)
    assert res.outcome is Outcome.PASS, res.summary


def test_imported_proof_modules_run_no_code_in_the_checker(tmp_path, needs_lean, monkeypatch):
    monkeypatch.setattr(lean_gate, "lean_source_violations", lambda *a, **k: [])
    root, spec = project(tmp_path, LOAD_TIME_CODE)
    res, ctx = gate(root, spec)
    assert res.outcome is Outcome.PASS, res.summary
    raw = (ctx.run_dir / checker_step(res)["raw"]).read_text(encoding="utf-8")
    assert "LOADED-BY" not in raw


def test_checker_axiom_whitelist_matches_standard_axioms():
    (whitelist,) = re.findall(r"def standardAxioms : Array Name := #\[(.*)\]", CHECKER_SOURCE)
    assert tuple(name.strip().lstrip("`") for name in whitelist.split(",")) == STANDARD_AXIOMS


def test_checker_source_imports_only_the_two_lean_modules_it_uses():
    assert [line for line in CHECKER_SOURCE.splitlines() if line.startswith("import")] == CHECKER_IMPORT_LINES
    assert "--" not in CHECKER_SOURCE and "/-" not in CHECKER_SOURCE


DEEP_NESTING = 200000
LOAD_FAILURE = CHECKER_LOAD_FAILURE_MARKER + "unknown module prefix 'Lemmas'\n"
REPORT_FIELDS = {"status": "checked", "detail": "", "axioms": [], "missing": [], "unsafe": [], "walked": 0}
ABSENT = object()
MALFORMED_REPORT_FIELDS = [
    ("axioms", ABSENT),
    ("axioms", None),
    ("axioms", False),
    ("axioms", {}),
    ("axioms", "sorryAx"),
    ("axioms", [5]),
    ("missing", ABSENT),
    ("missing", 0),
    ("missing", [None]),
    ("unsafe", ABSENT),
    ("unsafe", None),
    ("unsafe", ["T.rec", 1]),
    ("walked", ABSENT),
    ("walked", -1),
    ("walked", True),
    ("walked", "1"),
    ("status", 5),
    ("status", ABSENT),
    ("detail", None),
    ("extra", "field"),
]


def report(index: int, nonce: str = NONCE, **changed) -> str:
    fields = {"leanc": nonce, "idx": index, **REPORT_FIELDS, **changed}
    return json.dumps({key: value for key, value in fields.items() if value is not ABSENT})


@pytest.mark.parametrize(
    "stdout",
    [
        report(0) + "\nwarning: something\n",
        report(0, nonce="1234") + "\n",
        report(0) + "\n" + report(0) + "\n",
        report(3) + "\n",
        json.dumps({"leanc": NONCE, "idx": True}) + "\n",
        json.dumps({"leanc": NONCE, "import_error": "x"}) + "\n" + report(0) + "\n",
        json.dumps({"leanc": NONCE, "import_error": 5}) + "\n",
        json.dumps({"leanc": NONCE, "import_error": "x", "idx": 0}) + "\n",
        "[1, 2]\n",
        report(0)[:-1] + ', "axioms": []}\n',
        report(0)[:-1] + ', "status": "checked"}\n',
        report(0)[:-1] + f', "leanc": "{NONCE}"}}\n',
        report(0).replace("[]", "[" * DEEP_NESTING + "]" * DEEP_NESTING, 1) + "\n",
    ],
    ids=[
        "noise", "nonce", "duplicate", "index", "bool-index", "import-and-report", "import-type", "import-extra-key",
        "not-object", "repeated-axioms", "repeated-status", "repeated-nonce", "deep-nesting",
    ],
)
def test_unexpected_checker_output_is_error(stdout):
    with pytest.raises(GateAbort) as caught:
        parse_checker_output(stdout, NONCE, 2)
    assert caught.value.outcome is Outcome.ERROR


@pytest.mark.parametrize("field,value", MALFORMED_REPORT_FIELDS, ids=lambda case: repr(case)[:20])
def test_malformed_checker_report_is_error(field, value):
    stdout = report(0) + "\n" + report(1, **{field: value}) + "\n"
    with pytest.raises(GateAbort) as caught:
        parse_checker_output(stdout, NONCE, 2)
    assert caught.value.outcome is Outcome.ERROR
    assert "malformed report for theorem #1" in caught.value.summary


def test_load_failure_marker_is_the_checker_s_own_text():
    assert CHECKER_SOURCE.count(f'IO.eprintln ("{CHECKER_LOAD_FAILURE_MARKER}" ++ msg)') == 1
    assert checker_load_failure(f"{CHECKER_LOAD_FAILURE_MARKER}unknown module prefix 'L'\n") == "unknown module prefix 'L'"
    assert checker_load_failure("LeancCheck: malformed request\n") is None


def test_checker_output_parses_reports_and_import_errors():
    output = parse_checker_output("\n" + report(1) + "\n" + report(0) + "\n", NONCE, 2)
    assert sorted(output.reports) == [0, 1] and output.import_error is None
    output = parse_checker_output(json.dumps({"leanc": NONCE, "import_error": "clash"}) + "\n", NONCE, 2)
    assert output.reports == {} and output.import_error == "clash"


def fake_run(theorem_count: int = 2) -> lean_gate._LeanRun:
    run = lean_gate._LeanRun.__new__(lean_gate._LeanRun)
    run.theorems = [TheoremResult(f"t{i}", f"T.s{i}", f"T.p{i}") for i in range(theorem_count)]
    return run


def run_after_replay(modules: dict[str, str]) -> lean_gate._LeanRun:
    run = fake_run()
    run.details = {"replay": {"modules": modules}}
    return run


def proc(stdout: str = "", exit_code: int | None = 0, *, signal: int | None = None, truncated: bool = False,
         stderr: str = "boom"):
    return ProcResult(["lean"], "/", exit_code, signal, False, truncated, 0.0, stdout, stderr)


@pytest.mark.parametrize(
    "result,compiled,needle",
    [
        (proc(report(0) + "\n" + report(1), exit_code=1), ["P"], "exit code 1"),
        (proc(report(0) + "\n" + report(1), exit_code=None, signal=9), ["P"], "signal 9"),
        (proc(report(0) + "\n" + report(1), truncated=True), ["P"], "output limit"),
        (proc(report(0)), ["P"], "reported 1 of 2"),
        (proc(""), ["P"], "reported 0 of 2"),
        (proc(FORGED_REPORT + "\nnoise"), ["P"], "unexpected line"),
        (proc(json.dumps({"leanc": NONCE, "import_error": "clash"})), [], "clash"),
    ],
    ids=["exit", "signal", "truncated", "missing", "empty", "unparsable", "import-without-proofs"],
)
def test_checker_failures_are_gate_errors(result, compiled, needle):
    with pytest.raises(GateAbort) as caught:
        fake_run()._judge_checker_run(result, NONCE, compiled)
    assert caught.value.outcome is Outcome.ERROR and needle in caught.value.summary


def test_import_error_with_compiled_proofs_marks_every_theorem():
    run = fake_run()
    stdout = json.dumps({"leanc": NONCE, "import_error": "import Forged failed"})
    assert run._judge_checker_run(proc(stdout), NONCE, ["P"]) == {}
    assert {t.reason for t in run.theorems} == {"the proof modules cannot be imported together: import Forged failed"}
    assert {t.refused_by for t in run.theorems} == {MODULES_CLASH_RULE}
    assert not any(t.proved for t in run.theorems)


def test_load_failure_after_a_replay_rejection_marks_every_theorem():
    run = run_after_replay({"Lemmas": "rejected", "Proofs": "ok"})
    assert run._judge_checker_run(proc(exit_code=1, stderr=LOAD_FAILURE), NONCE, ["P"]) == {}
    assert {t.reason for t in run.theorems} == {
        "the proof modules cannot be imported together: unknown module prefix 'Lemmas'"
    }
    assert not any(t.proved for t in run.theorems)


@pytest.mark.parametrize(
    "result,modules,needle",
    [
        (proc(exit_code=1, stderr=LOAD_FAILURE), {"Proofs": "ok"}, "exit code 1"),
        (proc(exit_code=1, stderr=LOAD_FAILURE), {}, "exit code 1"),
        (proc(exit_code=None, signal=6, stderr=LOAD_FAILURE), {"Lemmas": "rejected"}, "signal 6"),
        (proc(exit_code=1, stderr="LeancCheck: malformed request\n"), {"Lemmas": "rejected"}, "exit code 1"),
    ],
    ids=["nothing-rejected", "nothing-replayed", "signal", "another-failure"],
)
def test_load_failure_is_a_gate_error_unless_the_replay_rejected_a_module(result, modules, needle):
    with pytest.raises(GateAbort) as caught:
        run_after_replay(modules)._judge_checker_run(result, NONCE, ["P"])
    assert caught.value.outcome is Outcome.ERROR and needle in caught.value.summary
