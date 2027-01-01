# Machine interface for AI agents and CI

[README](../README.md) · **English** · [简体中文](machine-interface.zh-Hans.md) · [繁體中文](machine-interface.zh-Hant.md)

This page is for programs that call Lean C: CI jobs and AI agents. It describes the JSON that each command prints, the files of a run, and the two ways in which an agent can repair code. Exit codes are in [Commands, statuses and settings](commands.md#statuses-and-exit-codes).

Contents:

- [JSON output](#json-output)
- [Files of a run](#files-of-a-run)
- [Hints in a failure](#hints-in-a-failure)
- [Repairing code with an agent](#repairing-code-with-an-agent)
- [What the repair policy rejects](#what-the-repair-policy-rejects)

## JSON output

Use `--json` and branch on the exit code or on `status`. With exit 2, 70 or 130, and when the interactive confirmation of `spec approve` is declined (exit 40), no JSON object is printed; the message is on stderr. A successful `generate` reports `status` `UNKNOWN` with `exit_code` 0. `leanc verify SPEC --json` prints:

```json
{
  "command": "verify", "status": "COUNTEREXAMPLE_FOUND", "exit_code": 13,
  "run_id": "verify-20261121T034210Z-7c8afd", "run_dir": ".../.leanc/runs/verify-...",
  "provider": null, "report": ".../report.md", "messages": ["..."],
  "verification": {
    "status": "...", "success": false, "spec_id": "...", "spec_version": 1, "spec_hash": "...",
    "source_hashes": {"src/array_lookup.c": "<sha256>", "...": "..."},
    "approval": {"...": "..."},
    "stages": [{"stage": "cbmc", "outcome": "FAIL", "status": "...", "required": true, "invoked": ["cbmc"],
                "duration_s": 1.2, "summary": "...", "tools": ["cbmc"], "failures": 3}],
    "detected_by": ["asan", "cbmc"], "reasons": ["..."], "assumptions": ["..."], "limitations": ["..."],
    "reason_codes": [{"code": "gate_failed", "stage": "cbmc", "location": null, "detail": "..."}],
    "failures": [{
      "id": "sanitizer:index_equals_count:asan:heap-buffer-overflow", "tool": "asan", "stage": "sanitizer",
      "kind": "...", "property_id": "...", "location": {"file": "src/array_lookup.c", "line": 9, "column": 16, "function": "array_lookup"},
      "inputs": [{"name": "argv", "value": "index_equals_count", "type": null}],
      "description": "...", "raw_ref": "raw/...", "ownership_trace": null
    }]
  }
}
```

`reason_codes` (also in `verification.json`, and listed under "Reason codes" in `verification.md` and `report.md`) is empty for a success status. Otherwise it explains the status by the required stages that did not pass (for `SPEC_UNAPPROVED`, by the spec check); each entry has `code`, `stage`, `location` (or `null`) and `detail`. An `INCONCLUSIVE` stage with specific codes lists only those; any other outcome first gives its generic code (`gate_failed`, `gate_skipped`, `gate_timeout`, `tool_error`, `gate_inconclusive`). The specific codes are `unwind_insufficient`, `vacuous_harness`, `vacuity_unchecked`, `unmodelled_callee`, `undeclared_function`, `project_text_differs`, `harness_condition_assigns`, `property_unproved` and `frama_c_model_only_proof`, and from the `inductive` gate also `inductive_step_failed`, `suspected_non_termination`, `contract_rejected` and `loop_without_contract`; `no_formal_gate` marks an `UNKNOWN` spec without a `cbmc` gate or a required `wp` gate. Branch on `status` and `exit_code`; the codes say why.

`source_hashes` gives the SHA-256 of every listed file the gates read, by path from the project root (after a repair, the repaired files); `spec_hash` stands for the spec. Before `verify`, `repair` or `run` reports a success, it compares the spec and every listed file with the workspace (a file that was absent must still be absent). If one differs, the run ends with `status` `UNKNOWN` (exit 20): `changed_during_run` lists the files and `verification.success` is `false`, while `verification.status`, `verification.exit_code`, `verification.reasons` and `verification.reason_codes` keep the verdict of the snapshot. `changed_during_run` also lists the edits that kept a repair from starting or from being written back, or ended it because the approval no longer held; it is absent when it is empty.

A failure is not compared, and neither is a repaired candidate that `--no-write` kept out of the workspace: its success describes only the candidate. A change after the comparison is not detected, so a step that ships the sources should check them itself, here from the project root with the output saved as `out.json`:

```sh
jq -r '.verification.source_hashes | to_entries[] | "\(.value)  \(.key)"' out.json | sha256sum --check --strict
```

`leanc spec review SPEC --json` prints `spec_id`, `version`, `spec_hash`, `changes_since_approval` (`null` before the first approval), `protected_files` and `editable_definitions`: `{"complete": bool, "target": str, "names": [{"name", "target", "used_by", "declared_at", "replaceable_in"}], "programs": [{"program", "tool", "read", "reason", "names", "replaceable"}], "not_computed": str|null}`. `used_by` lists the programs that use the name while no approved file linked into them defines it; `replaceable_in` lists the native drivers that define the name only in a non-strong form, and the harness when it defines the name in a file other than the harness file; `programs[].names` and `programs[].replaceable` are the same kinds per program.

`complete` is true when every named program was read. The inductive harness is always a program with `"read": false` and `"tool": "not read by any tool"`, so a spec with an `inductive` section always has `"complete": false`. It exits 0 when the list is complete or not applicable (C++, no harness and no native driver) and 30 when an approved program was `NOT READ`. It writes nothing into the project.

`leanc spec strength SPEC --json` prints the record it also stores as `strength.json`: `spec_id`, `version`, `spec_hash`, `approved`, `source_hashes`, `gates` (the judging gates), `gates_not_asked` (the other gates of the spec), `functions_not_judged` (`"file:line:name"` of every compiled function of which no changed version was judged), `generated`, `not_built`, `unchanged_object`, `not_started`, `stopped_by` (`max-mutants`, `time-budget` or `null`) and `mutants`: `[{"file", "line", "column", "function", "operator", "before", "after", "verdict", "outcomes"}]`. `verdict` is `survived`, `formal-gate-passed`, `no-verdict`, `caught` or `refused` (stopped by the compile or integrity gate, so not judged); `outcomes` maps each gate that ran to its outcome.

## Files of a run

Run directory layout:

```
.leanc/runs/<run_id>/
  run.json  report.md  leanc.log
  verify/                         (repair rounds: repair/round-N/verify/)
    verification.json  verification.md
    snapshot/   exact sources that were verified
    approved/   the protected files alone; harness and drivers are read again there and must stay the same
    raw/        raw tool output: cbmc-verify.json, compile/, integrity/, static_analysis/ (SARIF), sanitizer/, wp/, lean/
    logs/       stdout / stderr of the tool calls, numbered in execution order; not CBMC's answers (raw/), clang's syntax trees and the symbol tables of the cbmc gate
    build/
```

Console text, `report.md`, `verification.md` and `leanc.log` show a control character (other than newline and tab) as `\xNN`, so text taken from the code under test cannot rewrite the terminal. Files under `raw/` and `logs/` and the values in JSON output are not changed in this way.

## Hints in a failure

For a memory leak, the failure also carries [`ownership_trace`](gate-sanitizer.md#where-a-leaked-block-was-lost-ownership_trace).

When a test case ends with a wrong exit code, the failure's `explanation` quotes the last stderr lines of the test program. The code under test can write them too, so they are a hint, not evidence.

When the unwinding assertion of a loop in the editable code fails and the last iterations in CBMC's trace ran editable code only (no harness stub, header helper or library function, which may read new input) and wrote exactly the values of the iteration before them, the failure's `explanation`, the stage summary and the `repair` message say that these iterations changed nothing: check whether the loop makes progress before you raise the bound. It is a hint, not a proof of non-termination; the status stays `UNKNOWN` and the loop is not repaired automatically.

## Repairing code with an agent

There are two ways for an agent to fix code:

1. **External agent loop.** Run `leanc verify SPEC --json`. Read `verification.failures` (location, inputs, property) and `raw_ref`. Edit only the files listed in `sources.editable` (and `inductive.contracts` or `lean.proofs` when the spec has them), then verify again. Stop on exit 0, or on 40 (needs a human), 20/21/30 (not a code bug: inspect `reasons` and `reason_codes`; `loop_without_contract`, `contract_rejected` and `inductive_step_failed` ask for work on `inductive.contracts`; only a loop of the inductive harness needs a human, who writes that harness function without a loop). Exit 20 with `changed_during_run` is no reason to stop: the spec or a listed file changed while `verify` ran, so verify again.
2. **Built-in loop.** Run `leanc run SPEC --provider openai --json` (or `repair`). Lean C calls the model, policy-checks every patch and writes back only a candidate for which every required gate passes: a verified one (`VERIFIED_BOUNDED` / `VERIFIED_INDUCTIVE` / `PROVED`) or, for a spec with neither a `cbmc` nor a `wp` gate, one whose status stays `UNKNOWN` (`--no-write` does not write the repaired candidate back; in `run`, generating missing sources, or all of them with `--regenerate`, still writes `sources.editable`). An edit that you make to an editable file while the run works is kept: generated code is not written over it, no repair round starts, or the finished candidate stays in the run's `verified-candidate/` (only an edit in the moment between the last check and the write is not detected).

## What the repair policy rejects

Repair policy rejects these patches: writes outside the editable files, `__CPROVER_*` / `LEANC_*` / `__builtin_assume`, deleting `assert`, suppressing warnings or sanitizers, `#include` escapes, `system`/`exec`/`fork`/`socket`, inline asm, hollowing out the target function, and oversized patches. Repeated patches are detected as cycles. A change toward `UNKNOWN`/`TIMEOUT` is not an improvement, and a failure counts as fixed only when its gate reached a complete verdict on the new candidate (a gate that did not run, could not build its test program, broke, timed out or left something unchecked fixes nothing). Once no result of the remaining gates could make a candidate an improvement, those gates are `SKIPPED` in that round.

The next prompt shows the last rejected or reverted candidate: its diff, its policy violations, the errors and failures that are new or at another place, and the summary of every gate that ran without reaching a complete verdict on it. With the `inductive` gate, the contracts file must pass the clause grammar (`LOOP_CONTRACT`); in a round where only proof gates are open and `inductive` is one of them, a change to any other file is rejected before verification (`CONTRACTS_ONLY_ROUND`); and when the `inductive` gate did not pass at the start of the session, a candidate whose C code differs from the session's starting sources and that passes the `inductive` gate is rejected after verification (`INDUCTIVE_CODE_EDIT`): it is never accepted or written back, and its sources stay in `repair/round-<n>/blocked-candidate/` for a human. The `inductive` stage's reason codes count alongside failures when repair measures progress.
