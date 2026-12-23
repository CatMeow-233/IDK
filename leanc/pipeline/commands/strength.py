from __future__ import annotations

from collections import Counter
from typing import Any

from leanc.foundation.status import Status, exit_code
from leanc.foundation.workspace import Workspace
from leanc.pipeline.commands.console import Console, setup_logging
from leanc.pipeline.commands.session import spec_and_root, verify_options
from leanc.pipeline.controller import ensure_runs_dir
from leanc.pipeline.strength import StrengthRun, Verdict, judging_gates
from leanc.reports.json_report import write_json
from leanc.specs.approval import check_approval
from leanc.specs.loader import load_spec
from leanc.toolchain.context import new_run_id

RECORD_FILE = "strength.json"
NOT_RUN = "not run"
UNAPPROVED = "the spec is not approved; --check-unapproved measures it anyway"
NOT_JUDGED = (
    "compiled functions of which no changed version was judged (from a macro or a header, not recognised in the source text, every "
    "change dropped or refused, or none reached before the run stopped)"
)
LISTED = {
    Verdict.SURVIVED: "survivors, passed by every judging gate",
    Verdict.FORMAL_GATE_PASSED: "passed by a formal gate, not by every judging gate",
    Verdict.NO_VERDICT: "passed by no formal gate and refuted by none (timeout, tool error or no longer proved)",
}
EVIDENCE_ONLY = (
    "a survivor is not always a wrong program: it may behave like the original, or the approved text may leave that behaviour "
    "open. This is evidence for the reviewer only; it changes no verdict, no approval and no project file"
)


def _shown_mutant(mutant: dict[str, Any], gates: list[str]) -> str:
    change = f"{mutant['before'] or '(nothing)'}  ->  {mutant['after'] or '(removed)'}"
    outcomes = ", ".join(f"{gate} {mutant['outcomes'].get(gate, NOT_RUN)}" for gate in gates)
    return f"  {mutant['file']}:{mutant['line']}:{mutant['column']} {mutant['function']}() {mutant['operator']}: {change}  [{outcomes}]"


def strength_lines(record: dict[str, Any]) -> list[str]:
    gates, mutants = record["gates"], record["mutants"]
    verdicts = Counter(mutant["verdict"] for mutant in mutants)
    judged = [mutant for mutant in mutants if mutant["verdict"] != Verdict.REFUSED.value]
    lines = [f"spec strength {record['spec_id']} v{record['version']}: {len(judged)} changed program(s) judged of {record['generated']} generated"]
    if not record["approved"]:
        lines.append("the spec is NOT approved: its tests, harness and contract are measured as they are now")
    if record["gates_not_asked"]:
        lines.append(f"gates of the spec that were not asked: {', '.join(record['gates_not_asked'])}")
    if record["functions_not_judged"]:
        lines.append(f"{NOT_JUDGED}: {', '.join(record['functions_not_judged'])}")
    for gate in gates:
        counts = Counter(mutant["outcomes"].get(gate, NOT_RUN) for mutant in judged)
        lines.append(f"  {gate:<10} " + ", ".join(f"{outcome} {count}" for outcome, count in sorted(counts.items())))
    for verdict, heading in LISTED.items():
        lines.append(f"{heading}: {verdicts[verdict.value]}")
        lines += [_shown_mutant(mutant, gates) for mutant in mutants if mutant["verdict"] == verdict.value]
    return [
        *lines,
        f"refuted, and passed by no formal gate: {verdicts[Verdict.CAUGHT.value]}",
        f"not judged: {record['unchanged_object']} with unchanged optimised code, {record['not_built']} that do not build, "
        f"{verdicts[Verdict.REFUSED.value]} refused by the compile or integrity gate, {record['not_started']} not started"
        + (f" (--{record['stopped_by']})" if record["stopped_by"] else ""),
        EVIDENCE_ONLY,
    ]


def cmd_spec_strength(args) -> int:
    console = Console(args.json)
    spec_path, root = spec_and_root(args)
    spec = load_spec(spec_path)
    options = verify_options(args, root)
    judges = judging_gates(spec, options.gates)
    if not args.check_unapproved and not check_approval(spec, Workspace(root)).approved:
        console.err(f"leanc: {UNAPPROVED}")
        return exit_code(Status.SPEC_UNAPPROVED)
    run_dir = ensure_runs_dir(root) / new_run_id("strength-")
    setup_logging(run_dir / "leanc.log", args.verbose)
    record = StrengthRun(
        spec_path=spec_path, spec=spec, root=root, run_dir=run_dir, options=options, judges=judges,
        max_mutants=args.max_mutants, time_budget_s=args.time_budget,
    ).measure()
    write_json(record, run_dir / RECORD_FILE)
    console.emit(record)
    for line in strength_lines(record):
        console.info(line)
    console.info(f"record: {run_dir / RECORD_FILE}")
    return 0
