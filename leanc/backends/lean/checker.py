from __future__ import annotations

import json
from enum import Enum
from typing import NamedTuple

from leanc.backends.lean.steps import GateAbort
from leanc.foundation.errors import JSON_LOAD_ERRORS
from leanc.foundation.status import Outcome

CHECKER_FILE = "LeancCheck.lean"
CHECKER_REQUEST_FILE = "request.json"
CHECKER_ENVIRONMENT = {"LEAN_ABORT_ON_PANIC": "1"}
CHECKER_IMPORT_ERROR_KEY = "import_error"
CHECKER_LOAD_FAILURE_MARKER = "LeancCheck: the modules could not be loaded: "
CHECKER_NONCE_KEY = "leanc"
CHECKER_INDEX_KEY = "idx"
CHECKER_LINE_SEPARATOR = "\n"
CHECKER_STATUS_KEY = "status"
CHECKER_DETAIL_KEY = "detail"
CHECKER_AXIOMS_KEY = "axioms"
CHECKER_MISSING_KEY = "missing"
CHECKER_UNSAFE_KEY = "unsafe"
CHECKER_WALKED_KEY = "walked"
CHECKER_IMPORT_ERROR_KEYS = frozenset({CHECKER_NONCE_KEY, CHECKER_IMPORT_ERROR_KEY})
REPEATED_KEYS = None
CHECKER_REPORT_KEYS = frozenset(
    {
        CHECKER_NONCE_KEY,
        CHECKER_INDEX_KEY,
        CHECKER_STATUS_KEY,
        CHECKER_DETAIL_KEY,
        CHECKER_AXIOMS_KEY,
        CHECKER_MISSING_KEY,
        CHECKER_UNSAFE_KEY,
        CHECKER_WALKED_KEY,
    }
)


class CheckerStatus(str, Enum):
    SPEC_ERROR = "spec-error"
    UNPROVED = "unproved"
    CHECKED = "checked"


class CheckerOutput(NamedTuple):
    reports: dict[int, dict]
    import_error: str | None


def checker_request(
    nonce: str, search_dirs: list[str], spec_module: str, proof_modules: list[str], theorems: list[tuple[str, str]]
) -> str:
    return json.dumps(
        {
            "nonce": nonce,
            "dirs": search_dirs,
            "spec": spec_module,
            "proofs": proof_modules,
            "theorems": [[statement, proof] for statement, proof in theorems],
        }
    )


CHECKER_SOURCE = """\
import Lean.CoreM
import Lean.Replay
import Lean.Util.CollectAxioms

namespace LeancCheck
open Lean

def nm (s : String) : Name := (s.splitOn ".").foldl Name.mkStr Name.anonymous

def nameMem (n : Name) (xs : Array Name) : Bool := xs.any (fun m => Name.beq n m)

def deps (ci : ConstantInfo) : Array Name :=
  let a := ci.type.getUsedConstants
  let b := match ci.value? (allowOpaque := true) with
    | some v => v.getUsedConstants
    | none => #[]
  let c : Array Name := match ci with
    | .inductInfo v => v.ctors.toArray
    | .ctorInfo v => #[v.induct]
    | .recInfo v => (v.rules.toArray.map (fun r => r.rhs.getUsedConstants)).flatten
    | _ => #[]
  a ++ b ++ c

def infoIn (md : ModuleData) (c : Name) : Array ConstantInfo := md.constants.filter (fun ci => Name.beq ci.name c)

def duplicateCopies (env : Environment) (projectMods : Array Name) : NameMap (Array ConstantInfo) := Id.run do
  let names := env.header.moduleNames
  let data := env.header.moduleData
  let mut out : NameMap (Array ConstantInfo) := {}
  for i in [0:data.size] do
    let some md := data[i]? | continue
    unless (names[i]?).any (fun m => nameMem m projectMods) do continue
    for ci in md.constants do
      let some j := env.getModuleIdxFor? ci.name | continue
      unless j.toNat == i do
        let first := match data[j.toNat]? with
          | some fmd => infoIn fmd ci.name
          | none => #[]
        out := out.insert ci.name ((((out.find? ci.name).getD #[]).push ci) ++ first)
  return out

def storedUnderOwnNames (md : ModuleData) : Bool :=
  md.constNames.size == md.constants.size &&
    (md.constNames.zip md.constants).all (fun entry => Name.beq entry.1 entry.2.name)

def storedOnce (md : ModuleData) : Bool := Id.run do
  let mut seen : NameSet := NameSet.empty
  for n in md.constNames do
    if seen.contains n then return false
    seen := seen.insert n
  return true

def projectModulesFailing (env : Environment) (projectMods : Array Name) (holds : ModuleData → Bool) :
    Array Name := Id.run do
  let mut out : Array Name := #[]
  for (m, md) in env.header.moduleNames.zip env.header.moduleData do
    if nameMem m projectMods && !holds md then out := out.push m
  return out

def moduleList (mods : Array Name) : String := ", ".intercalate (mods.map Name.toString).toList

def walk (env : Environment) (dups : NameMap (Array ConstantInfo)) (root : Name) :
    Array Name × Array Name × Array Name × Nat := Id.run do
  let env := env.setExporting false
  let mut todo : Array Name := #[root]
  let mut seen : NameSet := NameSet.empty
  let mut axs : Array Name := #[]
  let mut miss : Array Name := #[]
  let mut unsafes : Array Name := #[]
  let mut n := 0
  while !todo.isEmpty do
    let c := todo.back!
    todo := todo.pop
    if seen.contains c then continue
    seen := seen.insert c
    n := n + 1
    let copies := (env.find? c).toArray ++ (dups.find? c).getD #[]
    if copies.isEmpty then miss := miss.push c
    if copies.any (fun ci => ci.isUnsafe || ci.isPartial) then unsafes := unsafes.push c
    if copies.any (fun ci => ci matches .axiomInfo _) then axs := axs.push c
    for ci in copies do
      for d in deps ci do
        unless seen.contains d do todo := todo.push d
  return (axs, miss, unsafes, n)

def union (a b : Array Name) : Array Name := b.foldl (fun acc x => if nameMem x acc then acc else acc.push x) a

structure Report where
  idx : Nat
  status : String
  detail : String
  axs : Array Name := #[]
  miss : Array Name := #[]
  unsafes : Array Name := #[]
  walked : Nat := 0

def render (nonce : String) (r : Report) : String :=
  Json.compress <| Json.mkObj [("leanc", Json.str nonce), ("idx", Json.num (JsonNumber.fromNat r.idx)),
    ("status", Json.str r.status), ("detail", Json.str r.detail),
    ("axioms", Json.arr (r.axs.map (fun a => Json.str (Name.toString a)))),
    ("missing", Json.arr (r.miss.map (fun a => Json.str (Name.toString a)))),
    ("unsafe", Json.arr (r.unsafes.map (fun a => Json.str (Name.toString a)))),
    ("walked", Json.num (JsonNumber.fromNat r.walked))]

def standardAxioms : Array Name := #[`propext, `Classical.choice, `Quot.sound]

abbrev EnvM := StateM Environment

instance : MonadEnv EnvM where
  getEnv := get
  modifyEnv := modify

def axiomsOf (env : Environment) (c : Name) : Array Name := (Lean.collectAxioms c : EnvM (Array Name)).run' env

def kernelOptions : Options := {}

def addChecked (env : Environment) (decl : Declaration) : Except Kernel.Exception Environment :=
  env.addDeclCore (Core.getMaxHeartbeats kernelOptions).toUSize (maxRecDepth.get kernelOptions).toUSize decl none

def replayed (env : Environment) (projectMods : Array Name) : IO (Except String Environment) := do
  let mut toolchain : Array Import := #[]
  let mut constants : Std.HashMap Name ConstantInfo := {}
  for (m, md) in env.header.moduleNames.zip env.header.moduleData do
    if nameMem m projectMods then
      toolchain := toolchain ++ md.imports.filter (fun i => !nameMem i.module projectMods)
      for ci in md.constants do constants := constants.insert ci.name ci
  let base ← importModules toolchain {} (trustLevel := 0) (loadExts := false)
  try return .ok (.ofKernelEnv (← base.toKernelEnv.replay constants))
  catch e => return .error ("the kernel refuses a declaration of the compiled modules: " ++ toString e)

def check (env : Environment) (fresh : Except String Environment) (dups : NameMap (Array ConstantInfo)) (idx : Nat)
    (stmt proof specMod : Name) (proofMods : Array Name) : IO Report := do
  let modOf := fun (c : Name) => (env.getModuleIdxFor? c).map (fun i => env.header.moduleNames[i.toNat]!)
  let some sci := env.find? stmt | return { idx, status := "spec-error", detail := "the statement is not defined" }
  unless (modOf stmt).any (fun m => Name.beq m specMod) do
    return { idx, status := "spec-error", detail := "the statement is not defined in the Lean spec file" }
  unless sci matches .defnInfo _ do
    return { idx, status := "spec-error", detail := "the statement is not a `def`" }
  unless sci.type.isProp && sci.levelParams.isEmpty do
    return { idx, status := "spec-error", detail := "the statement is not a `Prop` without universe parameters" }
  let (saxs, smiss, sunsafes, _) := walk env dups stmt
  unless sunsafes.isEmpty do
    return { idx, status := "spec-error", detail := "the statement itself depends on unsafe or partial constants",
             unsafes := sunsafes }
  let saxs := union saxs (axiomsOf env stmt)
  unless smiss.isEmpty && saxs.all (fun a => nameMem a standardAxioms) do
    return { idx, status := "spec-error", detail := "the statement itself depends on non-standard axioms",
             axs := saxs, miss := smiss }
  let some pci := env.find? proof | return { idx, status := "unproved", detail := "the proof constant is not defined" }
  unless (modOf proof).any (fun m => nameMem m proofMods) do
    return { idx, status := "unproved",
             detail := "the proof constant is not defined in a (successfully compiled) proof file" }
  let okKind := match pci with
    | .thmInfo _ => true
    | .defnInfo v => match v.safety with
      | .safe => true
      | _ => false
    | _ => false
  unless okKind do
    return { idx, status := "unproved",
             detail := "the proof constant is not a theorem or a safe definition (axiom/opaque/unsafe)" }
  unless pci.levelParams.isEmpty do
    return { idx, status := "unproved", detail := "the proof constant has universe parameters" }
  let chk := Name.mkStr `LeancCheck ("check_" ++ Nat.repr idx)
  let decl := Declaration.thmDecl { name := chk, levelParams := [], type := mkConst stmt, value := mkConst proof }
  let (axs, miss, unsafes, n) := walk env dups proof
  let axs := union axs (axiomsOf env proof)
  if miss.isEmpty && unsafes.isEmpty then
    match fresh with
    | .error refusal => return { idx, status := "unproved", detail := refusal }
    | .ok fresh =>
      if let .error e := addChecked fresh decl then
        return { idx, status := "unproved", detail := "the kernel rejected the proof for the approved statement: " ++
                 (← (e.toMessageData kernelOptions).toString) }
  return { idx, status := "checked", detail := "", axs, miss, unsafes, walked := n }

def nameClash (msg : String) : Bool :=
  msg.startsWith "import " && (msg.splitOn " failed, environment already contains '").length > 1

def importError (nonce msg : String) : String :=
  Json.compress <| Json.mkObj [("leanc", Json.str nonce), ("import_error", Json.str msg)]

structure Request where
  nonce : String
  dirs : Array String
  specMod : Name
  proofMods : Array Name
  theorems : Array (Name × Name)

def field (j : Json) (key : String) : Except String Json := j.getObjVal? key

def strings (j : Json) (key : String) : Except String (Array String) := do
  (← (← field j key).getArr?).mapM Json.getStr?

def theoremPair (j : Json) : Except String (Name × Name) := do
  match ← j.getArr? with
  | #[s, p] => pure (nm (← s.getStr?), nm (← p.getStr?))
  | _ => throw "a theorem entry is not a pair"

def parseRequest (text : String) : Except String Request := do
  let j ← Json.parse text
  let nonce ← (← field j "nonce").getStr?
  let dirs ← strings j "dirs"
  let specMod ← (← field j "spec").getStr?
  let proofMods ← strings j "proofs"
  let theorems ← (← (← field j "theorems").getArr?).mapM theoremPair
  pure { nonce, dirs, specMod := nm specMod, proofMods := proofMods.map nm, theorems }

end LeancCheck

open Lean LeancCheck in
def main (args : List String) : IO UInt32 := do
  let [requestFile] := args | IO.eprintln "LeancCheck: expected one request file"; return 2
  let .ok req := parseRequest (← IO.FS.readFile requestFile) | IO.eprintln "LeancCheck: malformed request"; return 2
  searchPathRef.modify (fun sp => sp ++ (req.dirs.map System.FilePath.mk).toList)
  let imports : Array Import := (#[`Lean, req.specMod] ++ req.proofMods).map (fun m => { module := m })
  let env ← try importModules imports {} (trustLevel := 0) (loadExts := false)
    catch e =>
      let msg := toString e
      if nameClash msg then
        IO.println (importError req.nonce msg)
        return 0
      IO.eprintln ("LeancCheck: the modules could not be loaded: " ++ msg)
      return 1
  let projectMods := #[req.specMod] ++ req.proofMods
  let misfiled := projectModulesFailing env projectMods storedUnderOwnNames
  unless misfiled.isEmpty do
    IO.println (importError req.nonce
      ("a compiled module stores a constant under another name: " ++ moduleList misfiled))
    return 0
  let repeated := projectModulesFailing env projectMods storedOnce
  unless repeated.isEmpty do
    IO.println (importError req.nonce ("a compiled module stores a constant twice: " ++ moduleList repeated))
    return 0
  let fresh ← replayed env projectMods
  let dups := duplicateCopies env projectMods
  let mut i := 0
  for (stmt, proof) in req.theorems do
    let r ← check env fresh dups i stmt proof req.specMod req.proofMods
    IO.println (render req.nonce r)
    i := i + 1
  return 0
"""


def checker_load_failure(stderr: str) -> str | None:
    _, marker, message = stderr.partition(CHECKER_LOAD_FAILURE_MARKER)
    return message.strip() if marker else None


def _object_unless_keys_repeat(pairs: list[tuple[str, object]]) -> dict | None:
    keys = [key for key, _ in pairs]
    return dict(pairs) if len(set(keys)) == len(keys) else REPEATED_KEYS


def _object_with_unique_keys(line: str) -> dict | None:
    try:
        value = json.loads(line, object_pairs_hook=_object_unless_keys_repeat)
    except JSON_LOAD_ERRORS:
        value = REPEATED_KEYS
    return value if isinstance(value, dict) else None


def _checker_line(line: str, nonce: str) -> dict:
    report = _object_with_unique_keys(line)
    if report is None or report.get(CHECKER_NONCE_KEY) != nonce:
        raise GateAbort(Outcome.ERROR, f"the trusted checker printed an unexpected line: {json.dumps(line[:200])}")
    return report


def _import_error(lines: list[dict]) -> str | None:
    errors = [line for line in lines if CHECKER_IMPORT_ERROR_KEY in line]
    if not errors:
        return None
    message = errors[0][CHECKER_IMPORT_ERROR_KEY]
    if len(lines) != 1 or set(errors[0]) != CHECKER_IMPORT_ERROR_KEYS or not isinstance(message, str):
        raise GateAbort(Outcome.ERROR, "the trusted checker reported an import failure together with other output")
    return message


def _is_count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _is_name_list(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(name, str) for name in value)


def _has_report_shape(report: dict) -> bool:
    return (
        set(report) == CHECKER_REPORT_KEYS
        and isinstance(report[CHECKER_STATUS_KEY], str)
        and isinstance(report[CHECKER_DETAIL_KEY], str)
        and _is_name_list(report[CHECKER_AXIOMS_KEY])
        and _is_name_list(report[CHECKER_MISSING_KEY])
        and _is_name_list(report[CHECKER_UNSAFE_KEY])
        and _is_count(report[CHECKER_WALKED_KEY])
    )


def checker_reports(lines: list[dict], theorem_count: int) -> dict[int, dict]:
    reports: dict[int, dict] = {}
    for report in lines:
        index = report.get(CHECKER_INDEX_KEY)
        if not _is_count(index) or index >= theorem_count:
            raise GateAbort(Outcome.ERROR, "the trusted checker reported an unknown theorem index")
        if index in reports:
            raise GateAbort(Outcome.ERROR, f"the trusted checker reported theorem #{index} twice (forged output?)")
        if not _has_report_shape(report):
            raise GateAbort(Outcome.ERROR, f"the trusted checker printed a malformed report for theorem #{index}")
        reports[index] = report
    return reports


def parse_checker_output(stdout: str, nonce: str, theorem_count: int) -> CheckerOutput:
    lines = [_checker_line(line.strip(), nonce) for line in stdout.split(CHECKER_LINE_SEPARATOR) if line.strip()]
    import_error = _import_error(lines)
    if import_error is not None:
        return CheckerOutput({}, import_error)
    return CheckerOutput(checker_reports(lines, theorem_count), None)
