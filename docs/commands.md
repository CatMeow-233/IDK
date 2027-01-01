# Commands, statuses and settings

[README](../README.md) · **English** · [简体中文](commands.zh-Hans.md) · [繁體中文](commands.zh-Hant.md)

This page lists every command, option, status, exit code and environment variable of Lean C. Use it when the short tables of the [README](../README.md) do not answer your question. It also explains the terms and the review screen that you see before you approve a spec.

Contents:

- [`leanc doctor`](#leanc-doctor)
- [Optional tools](#optional-tools)
- [Terms](#terms)
- [Names that the approved programs take from the editable code](#names-that-the-approved-programs-take-from-the-editable-code)
- [Commands](#commands)
- [Options](#options)
- [`leanc spec strength`](#leanc-spec-strength)
- [Statuses and exit codes](#statuses-and-exit-codes)
- [Environment variables](#environment-variables)
- [LLM providers](#llm-providers)

## `leanc doctor`

`leanc doctor` runs every tool for real and prints a fix for each failed check; it exits 30 when a required check fails. Add `--json` for machine-readable output (`{"ok": bool, "checks": [{name, ok, required, detail, fix}]}`). If the bubblewrap sandbox is unavailable, sanitizer tests are skipped and the overall status can be at most `UNKNOWN` (see [Security](security.md)).

The `cbmc` package of Ubuntu 24.04 is CBMC 5.95.1 and also installs `goto-cc` and `goto-instrument`, which only the opt-in `inductive` gate uses. Their doctor rows `goto-cc (inductive gate)`, `goto-instrument (inductive gate)` and `cbmc release pin (inductive gate)` are not required checks, so they never cause exit 30: they report whether both tools are found and whether `cbmc`, `goto-cc` and `goto-instrument` all print the tested release token `(cbmc-5.95.1)`. Without that, the `inductive` gate is `ERROR`. The bounded `cbmc` gate and the `wp` gate were measured on CBMC 5.95.1 and Frama-C 33.0 only: with another release they still run and can pass, and `leanc doctor` and the report's assumptions say so.

## Optional tools

Frama-C/WP, Lean 4, `clang++` and the two extra CBMC tools of the `inductive` gate are optional; the README says [what each of them adds](../README.md#optional-tools).

`leanc doctor` reports each of these tools. The Frama-C row is ok only where the `wp` gate can run: release 33 or newer, `why3`, and an OCaml compiler that builds Lean C's corrections of WP. When a tool is missing, its tests are skipped rather than failed (a missing `goto-cc` or `goto-instrument`, or a CBMC release other than 5.95.1, fails the real-tool inductive tests instead of skipping them).

## Terms

"V2" in this table means the optional tools: C++20, Frama-C/WP and Lean 4.

| Term | Meaning |
|---|---|
| project root | nearest ancestor directory that contains `leanc.yaml`, otherwise the spec's directory; `--project-root` overrides it. `spec draft` has no spec and uses the current directory unless `--project-root` is given |
| spec (`spec.yaml`) | trusted contract: target signature, contract, sources, compile/analysis/test/CBMC settings, required `gates`. Schema: [docs/spec-format.md](spec-format.md) |
| protected files | the spec, `sources.headers`, `verification.harness`, `tests.driver`, `inductive.harness`, and V2 ACSL headers and Lean spec/vectors. Generation and repair never write them |
| editable files | `sources.editable`, plus `lean.proofs` and `inductive.contracts` when the spec has those sections: the only files that repair may write (`generate` writes `sources.editable` only). They are not hashed into the approval |
| approval | `leanc spec approve` binds the spec's semantic hash and the SHA-256 of every protected file into a record signed with a key in `LEANC_HOME` (default `$XDG_CONFIG_HOME/leanc`, or `~/.config/leanc` when `XDG_CONFIG_HOME` is not set). Any change → `SPEC_UNAPPROVED` until re-approved, and `version` must increase. A rollback ledger rejects approvals that have been replaced |
| spec draft | `leanc spec draft` writes `drafts/<id>/` marked `provenance: ai-draft`: the spec, and the interface headers, harness and tests the model gave. When the draft's YAML cannot be read or the spec schema refuses it, the model is asked once more with the error and the refused YAML. A draft is never trusted until a human reviews and approves it |
| gate | one verifier stage: `compile`, `integrity` (mandatory; runs after a passing compile gate), `static_analysis`, `sanitizer`, `cbmc`, the opt-in `inductive`, and in V2 `wp` and `lean`. Success requires every required gate to run and pass |
| run | every `generate` / `verify` / `repair` / `run` creates `.leanc/runs/<run_id>/`. `spec draft` creates `.leanc/runs/draft-<UTC timestamp>-<hex>/` for its `leanc.log` and the `llm/` transcripts of a real provider; unless the command aborts (see exit 2) it writes no `run.json` there, so `report latest` skips it. `spec strength` likewise creates only `.leanc/runs/strength-<UTC timestamp>-<hex>/` with `leanc.log` and `strength.json` |

## Names that the approved programs take from the editable code

Names the approved programs take from the editable code. The review screen of the interactive `spec approve`, and `leanc spec review SPEC`, list functions and objects by link-level name (no macros, types or file-local names), per program, in three kinds of rows: names an approved program uses that no approved file linked into that program defines and that are no library name, so in that program only the editable code (the AI-written part) can define them (another approved program may define the same name for itself); names a native driver defines only in a non-strong form (any `nm` type other than the strong definitions `T`, `D`, `B`, `R`, the local letters and the undefined `U`, `w`, `v`: weak `W`/`V`, common `C`, unique `u`, indirect `i`, absolute `A`, unknown letters), so a definition in the editable code would replace the driver's own at link time or clash with it (integrity refuses such an editable definition); and names the verification harness defines in a file other than the harness file itself (as a rule a protected header), which the editable code can compile too, so CBMC keeps one body for both (the cbmc gate passes only if that definition means the same in both).

The target is always the first row. What the approved programs get from these names is, or can be, what the editable code defines: a harness that checks `crc_two(b) == crc32(0, b, 2)` while `crc32` is only declared in a protected header can compare editable code with editable code and still end `VERIFIED_BOUNDED`. (A driver that compares with its own `__attribute__((weak))` `crc32` cannot: integrity refuses the editable definition, see "[driver definitions](gate-integrity.md#driver-definitions-c-linux)" below.) The list is display only: it never blocks approval and never changes the approval record, the ledger, the JSON of `spec approve` or a verdict.

A complete list means that every named program was read by these rules, not that the editable code has no other route into an approved program (see [Limitations](limitations.md)). It is computed in a temporary copy (`/tmp/leanc-review-*`, removed afterwards) that holds the protected files and, at each editable path (`sources.editable`, `lean.proofs` and `inductive.contracts`), a placeholder whose first line is `#error leanc-spec-review-editable-file <path>` and whose second line is `.error "leanc-spec-review-editable-file <path>"`. Lean C never opens the editable files, and inside the sandbox the tools see only the copy, the system directories and the tools' own directories, so for a project outside those directories the content, existence, kind and size of the editable files change neither the list nor the running time.

An approved program that includes an editable file with `#include` (also through `__has_include` or the include search order) fails on the placeholder and is `NOT READ` ("includes the editable file ..."); a plain assembler `.include` in inline assembly fails the same way, as best effort only: inline assembly in an approved program can still read a file unnoticed by this list (`.incbin`, assembler macros), and the gates then refuse the driver (see "[approved files alone](gate-integrity.md#approved-files-alone)" below). The harness is read with `cbmc --show-symbol-table` (the names its function bodies and initialisers use that have no body and no initialiser, and its external definitions located outside the harness file; a definition in the harness file itself, also a tentative one such as `int g;`, counts as the harness's own, and the cbmc gate stops with `ERROR` when the editable code defines the name at another location), each native driver with `clang -c` (the sanitizer build's options) and `nm`.

Every named program other than the inductive harness is read whatever `spec.gates` says; when a program that no gate in `spec.gates` uses is `NOT READ`, the reason says so. The inductive harness (`inductive.harness`) is never read: it is always a `NOT READ` row (its tool reads "not read by any tool"), so the list of a C spec with an `inductive` section is never complete and `spec review` exits 30 for it (for a C++ spec the list is not computed and the exit code is 0); when `inductive.harness` names the same file as `verification.harness`, that file is read once, as the bounded harness, and the inductive row stays `NOT READ`, and a name that only the inductive harness takes from the editable code is not listed; the approver has to read that harness's text.

A name is listed when the editable code may define it (it is not `main`, a `nondet_*` name, a reserved name or on Lean C's C library list) and it is not a library name by the rules integrity uses. A program that cannot be read (tool missing, tool failure, timeout, unreadable output, a file missing or changed while it was read, an included editable file) is shown as `NOT READ` with the reason, never as an empty list. Each tool step stops after 30 s and the whole reading after 120 s, whatever `verification.timeout_s` says; a program not read in time is `NOT READ`. Before the tools start, the interactive `spec approve` (and `spec review` in text mode) prints one line to stderr with that maximum. `spec approve --yes` runs no tool; it prints one line that points to `leanc spec review`. For C++ specs the list is not computed.

## Commands

| Command | Purpose | Creates a run |
|---|---|---|
| `leanc doctor [--no-sandbox]` | toolchain, sandbox and LLM configuration check (`--no-sandbox` skips the sandbox check) | no |
| `leanc init [DIR] [--template safe-array-get] [--force]` | new project from a template | no |
| `leanc spec draft --id ID (--requirement TEXT \| --requirement-file F) [--title T] [--force]` | requirement → untrusted draft in `drafts/<id>/` (exit 40) | log directory only |
| `leanc spec approve SPEC --by NAME [--note N] [--yes]` | human approval (hash-lock + sign) | no |
| `leanc spec review SPEC` | the review screen of the interactive `spec approve`, without approving: spec hash, changes since approval, protected files with hashes, and the names the approved programs take from the editable code (exit 30 when an approved program was not read, which is always so for a C spec with an `inductive` section) | no |
| `leanc spec strength SPEC [--max-mutants N] [--time-budget SECONDS]` | evidence for the reviewer, C specs only: change the editable C code in small ways and list the changed programs that the approved tests, harness or contract let pass (see below); needs sources that already pass | log directory only |
| `leanc spec status SPEC` | approval state, signature validity, changes since approval (exit 40 when not approved) | no |
| `leanc spec show SPEC` | normalized spec, hash, effective CBMC checks | no |
| `leanc generate SPEC [--force]` | write `sources.editable` for an approved spec (exit 0 = generated, **not** verified; the recorded `status` is `UNKNOWN`). An answer the policy refuses is sent back to the model with its violations, an unreadable one once with the parse error: at most 3 answers, and a repeated answer ends the attempt | yes |
| `leanc verify SPEC` | run the verifier gates on the current sources | yes |
| `leanc repair SPEC [--max-rounds N] [--no-write]` | verify, then a counterexample-driven repair loop (`--max-rounds`: 0 to 20) | yes |
| `leanc run SPEC [--regenerate] [--no-repair] [--max-rounds N] [--no-write]` | spec check → generate (if missing) → verify → repair → re-verify → report (`--max-rounds`: 0 to 20) | yes |
| `leanc report [RUN\|latest] [--format md\|json]` | show a run's report; exits with that run's status, or 20 (STALE; `current_status` in the JSON output) if files changed after a successful run; a `generate` run with status `UNKNOWN` (generated, not verified) exits 0 | no |

## Options

Common options:

| Option | Commands | Effect |
|---|---|---|
| `--json` | all except `report` | single JSON object on stdout; logs go to stderr |
| `-v` | all except `report` | verbose log to stderr |
| `--project-root DIR` | spec, generate, verify, repair, run, report | override project root |
| `--gates a,b` | spec strength, verify, repair, run | run a subset of the spec's gates (result at most `UNKNOWN`); for `spec strength`, the gates that judge the changed programs |
| `--fail-fast` | spec strength, verify, repair, run | stop after the first gate that does not pass |
| `--timeout-scale X` | spec strength, verify, repair, run | multiply the tool timeouts (0.01 to 100); fixed limits are not scaled, such as the 2 s and the 4 s of CPU time per prover of a WP smoke test and tool version probes |
| `--jobs N` | spec strength, verify, repair, run | how many tool runs of one gate may be live at the same time (1 to 64; default `LEANC_JOBS`, else the CPU count, at most 4). Runs start side by side only while the sum of their memory limits fits into the free memory: with the default `memory_mb: 4096`, two CBMC runs need 8 GB. The number changes the time and nothing else: verdicts, texts and their order are the same (with two exceptions, which any two verifies with one job have too: a run that needs almost its whole time limit can end either way; and when one call of the SAT solver takes about as long as Lean C waits before it asks the second one, either can answer, so the solver named, the values of a counterexample and the inputs of the native replay, and with them what the replay finds, can differ), the durations of runs that overlapped add up to more than the gate took, and a run that was started early but not needed is stopped and not listed. Nothing runs beside the `wp` gate's proofs and smoke tests |
| `--no-sandbox` | spec strength, verify, repair, run | do not use bwrap; dynamic tests are `SKIPPED` → at most `UNKNOWN` |
| `--allow-unsandboxed` | spec strength, verify, repair, run | DANGEROUS: run untrusted test programs without a sandbox (only this flag can do it; `leanc.yaml` cannot) |
| `--check-unapproved` | spec strength, verify, repair, run | run the gates for information on an unapproved spec; the status stays `SPEC_UNAPPROVED` (`spec strength` has no status and says that the spec is not approved) |
| `--provider mock\|openai`, `--mock-dir D`, `--llm-timeout S` | spec draft, generate, repair, run | LLM selection |

## `leanc spec strength`

`leanc spec strength` shows concrete programs that the approved checks do not notice. It needs an implementation that already passes the judging gates, so use it after generation, or with `--check-unapproved` before re-approving a changed harness, test or contract. Each changed program differs from the current code in one place inside one function body: a swapped operator, a constant plus one, an `if` that is always false or always true, `return 0`, one dropped statement or `for` condition, or a function that returns at once from its second call on. A change that does not compile, or that compiles to the same optimised objects (`-O2`) as the original, is dropped.

Every other one goes through the compile and integrity gates and then the judging gates: the spec's `sanitizer` and `cbmc`, or the gates named with `--gates`. `inductive` (which brings `cbmc` with it), `wp` and `lean` run only when named, and next to a cheaper gate they judge only the programs that every cheaper gate passes. The changed programs are taken in a fixed pseudo-random order; at most `--max-mutants` (default 40) are verified, and none is started after `--time-budget` seconds (default 600), but one that is running is not cut short. `--fail-fast` skips the remaining gates of a changed program after the first one that does not pass: faster, but the second list below stays incomplete.

The output names the gates of the spec that were not asked and the compiled functions of which no changed version was judged: a macro or a header wrote them, Lean C does not recognise their form in the source text (`int (f)(void) {`), every change of them was dropped or refused, or the run stopped before it reached them. It counts the outcomes of the gates that were asked, and lists:

- survivors: every judging gate passes the changed program;
- programs that a formal gate (`cbmc`, `inductive`, `wp`) passes although another gate does not, for example a change that only a test notices;
- programs that no formal gate passes and no gate refutes: a timeout, a tool error, or a contract that is no longer proved.

A survivor is not always a wrong program: it may behave like the original, or the approved text may leave that behaviour open. No survivor does not mean that the spec is complete: only these small changes were tried. The command changes no verdict, no approval and no project file, and exits 0 whatever it finds (2 when the current sources do not pass the judging gates, when Lean C recognises no function to change, or when the approval or a listed file other than the editable C code changed during the run; 40 when the spec is not approved).

## Statuses and exit codes

| exit | status | meaning |
|---|---|---|
| 0 | `PROVED` | required `wp` gate proved the approved ACSL contract and all RTE guards (smoke tests clean), WP applies every semantic `compile.flags` entry and the build's `char` signedness, and the code has no model gap. Only source of `PROVED` |
| 0 | `VERIFIED_INDUCTIVE` | opt-in: everything `VERIFIED_BOUNDED` needs, plus a required `inductive` gate that passed. CBMC with DFCC loop contracts showed that every execution of `main()` of the protected inductive harness as written, with at most one call of a claimed function (`inductive.functions`) per path, satisfies the harness assertions that execute on it and the mandatory check classes only, with every contracted loop proved by induction (invariant at entry and after one step, assigns, decreases); non-const static objects start arbitrary and allocations succeed. The harness's `LEANC_ASSUME`s are only an upper bound of the covered states (its other code narrows them too, unreported); functions that are not claimed and the extra `verification.checks` classes have only the bounded result; the known gaps are under [Limitations](limitations.md). **Never promoted to `PROVED`** |
| 0 | `VERIFIED_BOUNDED` | no violation for the inputs the approved harness allows, within the unwind bound; all loops fully unwound; harness non-vacuous. **Never promoted to `PROVED`** |
| 10 | `COMPILE_ERROR` | compiler errors (or warnings with `warnings_policy: block`) |
| 11 | `STATIC_ANALYSIS_WARNING` | analyzer finding with `policy: block`, or an integrity-gate violation |
| 12 | `RUNTIME_TEST_FAILED` | sanitizer report, a wrong exit code or output, or a Lean test-vector mismatch, also when only the project's own build has it |
| 13 | `COUNTEREXAMPLE_FOUND` | CBMC found a concrete counterexample (a real execution path, valid even with an insufficient unwind), or a Frama-C/WP prover reported a proof goal invalid (that failure has the goal's location but no inputs or trace). The `inductive` gate never reports a counterexample |
| 20 | `UNKNOWN` | inconclusive: unwind too small, vacuous harness, an input that fails in the compiled program although CBMC found no violation, skipped gate, gate subset, no formal gate (C++), unproved goals, a WP proof under `compile.flags` or a build target `char` signedness that Frama-C does not apply, code that WP's model does not cover (see [model gaps](gate-wp.md#model-gaps-wp)), an `inductive` gate that is `INCONCLUSIVE` (a loop without a contract, a rejected or unproved loop contract, an unproved property, an unreached probe, an undeclared function); also a success that was withdrawn because the spec or a listed file changed while the run was working |
| 21 | `TIMEOUT` | a required tool timed out |
| 30 | `TOOL_ERROR` | a tool crashed or produced unparsable output, or the `inductive` gate is `ERROR` (CBMC tools of an untested release, a broken harness or trusted-symbol rule); also when the provider, once set up, fails during generation or the generated code is rejected (`generate`, `run`), when `run` cannot set up the provider for generation, or when a repair is needed and the provider cannot be set up (`repair`, `run`; the verification verdict stays in `initial_status` / `verification.status`, the reason is in `messages`) |
| 40 | `SPEC_UNAPPROVED` | no valid approval for the current spec and protected files |
| 50 | `REPAIR_EXHAUSTED` | repair loop ended without success; it leaves the workspace unchanged |
| 2 | — | usage or input error. If the command had already created its run directory, that run is recorded with status `TOOL_ERROR`, so `report` on it exits 30 (`spec strength` never writes a run record) |
| 70 | — | internal error (traceback on stderr) |
| 130 | — | interrupted (Ctrl-C) |

"No counterexample found" is not success. A timeout, a tool error, an unparsable result or a skipped gate never counts as success. A required `inductive` gate that does not pass makes the result at best `UNKNOWN`; when every required gate passes, a required `wp` gate gives `PROVED` rather than `VERIFIED_INDUCTIVE`. The aggregation rules are in [docs/status-semantics.md](status-semantics.md).

## Environment variables

| Variable | Meaning |
|---|---|
| `LEANC_HOME` | approval key and ledger directory (default `$XDG_CONFIG_HOME/leanc`, or `~/.config/leanc` when `XDG_CONFIG_HOME` is not set); keep it outside the workspace |
| `LEANC_JOBS` | default of `--jobs` |
| `LEANC_CLANG`, `LEANC_CLANGXX`, `LEANC_CBMC` | tool paths |
| `LEANC_GOTO_CC`, `LEANC_GOTO_INSTRUMENT` | `goto-cc` and `goto-instrument` for the `inductive` gate; otherwise `PATH` is searched. Together with `cbmc`, they must report the same tested release (5.95.1) |
| `LEANC_LLVM_DWARFDUMP` | `llvm-dwarfdump` of clang's LLVM major version (the `cbmc` gate reads record layouts with it); otherwise the directory of the real clang binary, `/usr/lib/llvm-<major>/bin`, `/usr/bin/llvm-dwarfdump-<major>`, then `llvm-dwarfdump-<major>` and `llvm-dwarfdump` on `PATH` are searched, and the first one of clang's major version is used; when none has it, the first one found is reported as a mismatch |
| `LEANC_CADICAL` | the second SAT solver, `cadical` 2.1.2 (ships with Lean 4.35.0) or 1.7.3 (package `cadical` of Ubuntu 24.04); otherwise the one beside `lean`, then `PATH`. Another release, or a path with characters other than letters, digits and `_./+@,-`, is not used; any other value, such as `none`, switches it off |
| `LEANC_FRAMAC` | `frama-c` (>= 33, with WP); otherwise `PATH` and `/opt/opam/*/bin` are searched |
| `LEANC_LEAN` | `lean` (toolchain with `leanchecker`); otherwise `PATH` and `/opt/lean/*/bin` are searched |

## LLM providers

**mock** (the default when `leanc.yaml` sets no provider). It reads fixtures from `<project>/mock/` (override with `--mock-dir`):

```
mock/
  spec_draft.yaml, harness_draft.c, tests_draft.c    returned by `spec draft`
  generate/<editable paths>        e.g. generate/src/safe_ratio.c
  repair/round-<N>.json            {"root_cause": "...", "rationale": "...", "files": {"src/x.c": "<full content>"}}
                                   or "patch": "<unified diff>" instead of "files"; a missing round = no proposal
```

**openai** (any OpenAI-compatible chat-completions endpoint):

| Variable | Meaning |
|---|---|
| `LEANC_API_KEY` (or `OPENAI_API_KEY`) | API key. Redacted from logs, reports and transcripts; never passed to subprocesses. It may be empty for a local server set through `LEANC_BASE_URL` |
| `LEANC_MODEL` | model name (required) |
| `LEANC_BASE_URL` | default `https://api.openai.com/v1` |
| `LEANC_ALLOW_INSECURE_HTTP=1` | allow sending the API key over plain `http://` to a host that is not loopback. Without it such a `LEANC_BASE_URL` is refused whenever a key is set (`OPENAI_API_KEY` counts); `localhost`, `*.localhost`, loopback IPs and endpoints without a key are always allowed |
| `LEANC_LLM_TIMEOUT` | request timeout in seconds |
| `LEANC_LLM_MAX_RETRIES` | retries for transient errors |
| `LEANC_LLM_MAX_TOKENS` | max completion tokens (raise it if you see `finish_reason=length`) |
| `LEANC_LLM_TEMPERATURE` | number or `default` |
| `LEANC_LLM_JSON_MODE=1` | send `response_format: json_object` |
| `LEANC_LLM_PROXY` | `env` (use `HTTPS_PROXY`) or `none` |

```bash
export LEANC_API_KEY=... LEANC_MODEL=<model>
leanc spec draft --id my-func --requirement "Implement ..." --provider openai   # untrusted draft -> review -> approve
leanc run path/to/spec.yaml --provider openai --json
```

Prompts are in `leanc/llm/prompts/`. For a C spec the generation and repair prompts state the rules up front: the library functions editable code may call, and the rules of the policy check and the integrity gate, taken from the checkers' own tables (`leanc/repair/code_rules.py`). Record the model, temperature and prompt version yourself when you evaluate a model.
