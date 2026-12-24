from __future__ import annotations

import json
import secrets
import time
from pathlib import Path
from typing import NamedTuple

from leanc.backends.lean.steps import GateAbort, StepRunner, excerpt, run_relative
from leanc.foundation.errors import JSON_LOAD_ERRORS

VACUITY_FILE = "LeancVacuity.lean"
NONCE_BYTES = 8
VACUITY_BUDGET_S = 60.0
EVIDENCE_KEY = "hypotheses"
NONCE_FIELD = "leanc"
NAME_FIELD = "name"
STATUS_FIELD = "status"
DETAIL_FIELD = "detail"
EVIDENCE_FIELDS = frozenset({NONCE_FIELD, NAME_FIELD, STATUS_FIELD, DETAIL_FIELD})
SATISFIABLE = "hypotheses-satisfiable"
NO_SMALL_WITNESS = "no-small-witness"
NOT_ANALYSED = "not-analysed"
NO_HYPOTHESES = "no-hypotheses"

VACUITY_BODY = """\
open Lean Meta

namespace LeancVacuity

def WINDOW : Int := 3
def CAP : Nat := 4096

def intLits : List Expr := (List.range (2 * WINDOW.toNat + 1)).map (fun i => toExpr ((Int.ofNat i) - WINDOW))
def natLits : List Expr := (List.range (WINDOW.toNat + 1)).map (fun n => toExpr n)

def litsFor (t : Expr) : Option (List Expr) :=
  if t.isConstOf ``Int then some intLits
  else if t.isConstOf ``Nat then some natLits
  else none

def evalClosed (p : Expr) : MetaM (Option Bool) := do
  try
    let r ← withTransparency .all (whnf (← mkDecide p))
    if r.isConstOf ``Bool.true then return some true
    else if r.isConstOf ``Bool.false then return some false else return none
  catch _ => return none

partial def search (fvs : Array Expr) (lits : Array (List Expr)) (hyps : Array Expr)
    (i : Nat) (acc : Array Expr) : MetaM (Option (Array Expr)) := do
  if i < fvs.size then
    for v in lits[i]! do
      if let some w ← search fvs lits hyps (i + 1) (acc.push v) then return some w
    return none
  else
    for hy in hyps do
      match ← evalClosed (hy.replaceFVars fvs acc) with
      | some true => pure ()
      | some false => return none
      | none => throwError "undecidable"
    return some acc

def analyzeType (prop : Expr) : MetaM (String × String) :=
  forallTelescope prop fun fvs _ => do
    let mut fvsD := #[]
    let mut lits := #[]
    let mut hyps := #[]
    let mut unsupported : Option String := none
    for fv in fvs do
      let t ← inferType fv
      if (← isProp t) then hyps := hyps.push fv
      else match litsFor t with
        | some vs => fvsD := fvsD.push fv; lits := lits.push vs
        | none => unsupported := some (toString (← ppExpr t))
    let hypTypes ← hyps.mapM inferType
    if hypTypes.isEmpty then return ("no-hypotheses", "the statement has no hypotheses to satisfy")
    if let some ty := unsupported then return ("not-analysed", s!"binder of unsupported type {ty}")
    let combos := lits.foldl (fun n l => n * l.length) 1
    if combos > CAP then return ("not-analysed", s!"{fvsD.size} enumerated binders exceed the search budget")
    try
      match ← search fvsD lits hypTypes 0 #[] with
      | some w =>
        let parts ← (fvsD.zip w).mapM (fun (fv, v) => do pure s!"{← ppExpr fv} = {← ppExpr v}")
        let joined := String.intercalate ", " parts.toList
        return ("hypotheses-satisfiable", s!"witness {joined}")
      | none => return ("no-small-witness", s!"no assignment in [-{WINDOW}, {WINDOW}] satisfies the hypotheses")
    catch _ => return ("not-analysed", "a hypothesis is not decidable on ground values")

def render (nonce name status detail : String) : String :=
  Json.compress <| Json.mkObj [("leanc", Json.str nonce), ("name", Json.str name),
    ("status", Json.str status), ("detail", Json.str detail)]

def analyze (nonce : String) (nm : Name) : MetaM String := do
  match (← getEnv).find? nm with
  | none => return render nonce nm.toString "not-analysed" "the statement is not defined"
  | some ci =>
    match ci.value? (allowOpaque := true) with
    | none => return render nonce nm.toString "not-analysed" "the statement has no body"
    | some prop =>
      let (status, detail) ← analyzeType prop
      return render nonce nm.toString status detail

end LeancVacuity
"""


class VacuityEvidence(NamedTuple):
    per_statement: dict[str, dict]
    note: str | None
    raw: str | None


def vacuity_source(spec_module: str, nonce: str, statements: list[str]) -> str:
    names = ", ".join("`" + name for name in statements)
    tail = (
        "run_meta do\n"
        f"  for nm in ([{names}] : List Lean.Name) do\n"
        f'    IO.println (← LeancVacuity.analyze "{nonce}" nm)\n'
    )
    return f"import Lean\nimport {spec_module}\n{VACUITY_BODY}\n{tail}"


def _evidence_line(line: str, nonce: str) -> dict | None:
    try:
        value = json.loads(line)
    except JSON_LOAD_ERRORS:
        value = None
    if not isinstance(value, dict) or set(value) != EVIDENCE_FIELDS or value.get(NONCE_FIELD) != nonce:
        return None
    if not all(isinstance(value[field], str) for field in EVIDENCE_FIELDS):
        return None
    return value


def parse_evidence(stdout: str, nonce: str) -> dict[str, dict]:
    found: dict[str, dict] = {}
    for raw in stdout.splitlines():
        line = raw.strip()
        if not line:
            continue
        value = _evidence_line(line, nonce)
        if value is not None:
            found[value[NAME_FIELD]] = {"status": value[STATUS_FIELD], "detail": value[DETAIL_FIELD]}
    return found


def hypotheses_evidence(
    runner: StepRunner, work: Path, spec_out: Path, spec_module: str, statements: list[str]
) -> VacuityEvidence:
    nonce = secrets.token_hex(NONCE_BYTES)
    work.mkdir(parents=True, exist_ok=True)
    (work / VACUITY_FILE).write_text(vacuity_source(spec_module, nonce, statements), encoding="utf-8")
    original = runner.deadline
    runner.deadline = min(original, time.monotonic() + VACUITY_BUDGET_S)
    try:
        proc, raw = runner.run(
            "hypotheses-evidence",
            [runner.tc.lean, VACUITY_FILE],
            cwd=work,
            lean_path=[spec_out],
            ro=[work, spec_out],
            rw=[],
        )
    except GateAbort as abort:
        return VacuityEvidence({}, abort.summary, None)
    finally:
        runner.deadline = original
    if proc.exit_code != 0 and not proc.stdout.strip():
        return VacuityEvidence({}, f"the evidence probe did not run ({excerpt(proc.stderr or proc.stdout)})", None)
    return VacuityEvidence(parse_evidence(proc.stdout, nonce), None, run_relative(runner.ctx, raw))
