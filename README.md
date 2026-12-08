# Lean C

**English** · [简体中文](README.zh-Hans.md) · [繁體中文](README.zh-Hant.md)

Spec-first, verifier-checked AI code generation for C17 (plus C++20, Frama-C/WP and Lean 4 in V2). Research prototype.

An AI writes the code. Independent tools decide whether it is correct, and they check it against a spec that a human has approved and hash-locked. Those tools are Clang, the Clang Static Analyzer, ASan/UBSan/LSan, CBMC and, optionally, Frama-C/WP and Lean 4.

```
requirement -> spec draft (untrusted) -> human approval (hash-locked, HMAC-signed)
  -> code generation -> compile -> integrity gate -> static analysis -> sanitizer tests
  -> CBMC -> (V2) Frama-C/WP -> (V2, optional) Lean 4
  -> counterexample -> AI repair (policy-checked, max N rounds) -> re-verify -> JSON / Markdown report
```

Contents: [Install](#install) · [Quick start](#quick-start) · [Concepts](#concepts) · [Commands](#commands) · [Statuses and exit codes](#statuses-and-exit-codes) · [Gate rules](#gate-rules) · [Machine interface (AI agents / CI)](#machine-interface-ai-agents--ci) · [LLM providers](#llm-providers) · [Configuration](#configuration) · [V2 tools](#v2-optional-tools) · [Examples](#examples) · [Developing Lean C](#developing-lean-c) · [Limitations](#limitations)

---

## Install

You need Linux or WSL2 (the commands below are for Ubuntu 24.04) and Python 3.11 or newer.

```bash
sudo apt-get install -y clang-18 libclang-rt-18-dev llvm-18 cbmc gcc bubblewrap
pip install -e ".[dev]"          # runtime deps: pydantic, PyYAML; dev: pytest
leanc doctor                     # probes clang, analyzer, sanitizers, gcc, CBMC, bwrap sandbox + network isolation, LLM config
```

`leanc doctor` runs every tool for real and prints a fix for each failed check; it exits 30 when a required check fails. Add `--json` for machine-readable output (`{"ok": bool, "checks": [{name, ok, required, detail, fix}]}`). If the bubblewrap sandbox is unavailable, sanitizer tests are skipped and the overall status can be at most `UNKNOWN` (see [Security](docs/security.md)).

## Quick start

All of the following runs offline; no API key is needed.

```bash
leanc init demo                                   # template: spec.yaml, include/, harness/, tests/, src/, leanc.yaml
leanc verify demo/spec.yaml                       # SPEC_UNAPPROVED (exit 40): nothing is claimed without an approved spec
# a human reviews demo/spec.yaml, demo/harness/, demo/tests/, demo/include/, then:
leanc spec review demo/spec.yaml                  # the review screen, with the names the approved programs take from the editable code
leanc spec approve demo/spec.yaml --by alice      # interactive confirmation; --yes skips it
leanc verify demo/spec.yaml                       # VERIFIED_BOUNDED (exit 0)
leanc report latest --project-root demo           # Markdown; --format json for JSON
```

The full loop, using a shipped example with a bug (generate → verify → counterexample → repair → re-verify):

```bash
cp -r examples/div_by_zero /tmp/dz
leanc spec approve /tmp/dz/spec.yaml --by alice --yes
leanc run /tmp/dz/spec.yaml --provider mock --regenerate
#   initial         COUNTEREXAMPLE_FOUND  (den == 0; INT_MIN / -1)
#   repair round 1: COUNTEREXAMPLE_FOUND  accepted (improvement; continuing)
#   repair round 2: VERIFIED_BOUNDED      accepted (verified)
#   STATUS          VERIFIED_BOUNDED
```

`--provider mock` replays the fixed fixtures in the example's `mock/` directory. It is deterministic and does not measure an LLM; reports label it as mock output.

## Concepts

| Term | Meaning |
|---|---|
| project root | nearest ancestor directory that contains `leanc.yaml`, otherwise the spec's directory; `--project-root` overrides it. `spec draft` has no spec and uses the current directory unless `--project-root` is given |
| spec (`spec.yaml`) | trusted contract: target signature, contract, sources, compile/analysis/test/CBMC settings, required `gates`. Schema: [docs/spec-format.md](docs/spec-format.md) |
| protected files | the spec, `sources.headers`, `verification.harness`, `tests.driver`, and V2 ACSL headers and Lean spec/vectors. Generation and repair never write them |
| editable files | `sources.editable`: the only files that generation and repair may write |
| approval | `leanc spec approve` binds the spec's semantic hash and the SHA-256 of every protected file into a record signed with a key in `LEANC_HOME` (default `$XDG_CONFIG_HOME/leanc`, or `~/.config/leanc` when `XDG_CONFIG_HOME` is not set). Any change → `SPEC_UNAPPROVED` until re-approved, and `version` must increase. A rollback ledger rejects approvals that have been replaced |
| spec draft | `leanc spec draft` writes `drafts/<id>/` marked `provenance: ai-draft`. It is never trusted until a human reviews and approves it |
| gate | one verifier stage: `compile`, `integrity` (mandatory; runs after a passing compile gate), `static_analysis`, `sanitizer`, `cbmc`, and in V2 `wp` and `lean`. Success requires every required gate to run and pass |
| run | every `generate` / `verify` / `repair` / `run` creates `.leanc/runs/<run_id>/`. `spec draft` creates `.leanc/runs/draft-<UTC timestamp>-<hex>/` for its `leanc.log` and the `llm/` transcripts of a real provider; unless the command aborts (see exit 2) it writes no `run.json` there, so `report latest` skips it |

Rule for any agent: never edit protected files, and never run `spec approve` on a human's behalf. Approval is the trust boundary.

Names the approved programs take from the editable code. The review screen of the interactive `spec approve`, and `leanc spec review SPEC`, list functions and objects by link-level name (no macros, types or file-local names), per program, in three kinds of rows: names an approved program uses that no approved file linked into that program defines and that are no library name, so in that program only the editable code (the AI-written part) can define them (another approved program may define the same name for itself); names a native driver defines only in a non-strong form (any `nm -P` type other than the strong definitions `T`, `D`, `B`, `R`, the local letters and the undefined `U`, `w`, `v`: weak `W`/`V`, common `C`, unique `u`, indirect `i`, absolute `A`, unknown letters), so a definition in the editable code may replace the driver's own at link time or clash with it; and names the verification harness defines in a file other than the harness file itself (as a rule a protected header), which the editable code can compile too, so CBMC keeps one body for both (the cbmc gate does not stop there, because both definitions have the same location). The target is always the first row. What the approved programs get from these names is, or can be, what the editable code defines: a harness that checks `crc_two(b) == crc32(0, b, 2)` while `crc32` is only declared in a protected header, or a test driver that compares with its own `__attribute__((weak))` `crc32`, can compare editable code with editable code and still end `VERIFIED_BOUNDED`. The list is display only: it never blocks approval and never changes the approval record, the ledger, the JSON of `spec approve` or a verdict. A complete list means that every named program was read by these rules, not that the editable code has no other route into an approved program (see Limitations). It is computed in a temporary copy (`/tmp/leanc-review-*`, removed afterwards) that holds the protected files and, at each editable path (`sources.editable` and `lean.proofs`), a placeholder whose first line is `#error leanc-spec-review-editable-file <path>` and whose second line is `.error "leanc-spec-review-editable-file <path>"`. Lean C never opens the editable files, and inside the sandbox the tools see only the copy, the system directories and the tools' own directories, so for a project outside those directories the content, existence, kind and size of the editable files change neither the list nor the running time. An approved program that includes an editable file with `#include` (also through `__has_include` or the include search order) fails on the placeholder and is `NOT READ` ("includes the editable file ..."); a plain assembler `.include` in inline assembly fails the same way, as best effort only: inline assembly in an approved program can still read a file unnoticed (`.incbin`, assembler macros). The harness is read with `cbmc --show-symbol-table` (the names its function bodies and initialisers use that have no body and no initialiser, and its external definitions located outside the harness file; a definition in the harness file itself, also a tentative one such as `int g;`, counts as the harness's own, and the cbmc gate stops with `ERROR` when the editable code defines the name at another location), each native driver with `clang -c` (the sanitizer build's options) and `nm -P`. Every named program is read whatever `spec.gates` says; when a program that no gate in `spec.gates` uses is `NOT READ`, the reason says so. A name is listed when the editable code may define it (it is not `main`, a `nondet_*` name, a reserved name or on Lean C's C library list) and it is not a library name by the rules integrity uses. A program that cannot be read (tool missing, tool failure, timeout, unreadable output, a file missing or changed while it was read, an included editable file) is shown as `NOT READ` with the reason, never as an empty list. Each tool step stops after 30 s and the whole reading after 120 s, whatever `verification.timeout_s` says; a program not read in time is `NOT READ`. Before the tools start, the interactive `spec approve` (and `spec review` in text mode) prints one line to stderr with that maximum. `spec approve --yes` runs no tool; it prints one line that points to `leanc spec review`. For C++ specs the list is not computed.

## Commands

| Command | Purpose | Creates a run |
|---|---|---|
| `leanc doctor [--no-sandbox]` | toolchain, sandbox and LLM configuration check (`--no-sandbox` skips the sandbox check) | no |
| `leanc init [DIR] [--template safe-array-get] [--force]` | new project from a template | no |
| `leanc spec draft --id ID (--requirement TEXT \| --requirement-file F) [--title T] [--force]` | requirement → untrusted draft in `drafts/<id>/` (exit 40) | log directory only |
| `leanc spec approve SPEC --by NAME [--note N] [--yes]` | human approval (hash-lock + sign) | no |
| `leanc spec review SPEC` | the review screen of the interactive `spec approve`, without approving: spec hash, changes since approval, protected files with hashes, and the names the approved programs take from the editable code (exit 30 when an approved program could not be read) | no |
| `leanc spec status SPEC` | approval state, signature validity, changes since approval (exit 40 when not approved) | no |
| `leanc spec show SPEC` | normalized spec, hash, effective CBMC checks | no |
| `leanc generate SPEC [--force]` | write `sources.editable` for an approved spec (exit 0 = generated, **not** verified; the recorded `status` is `UNKNOWN`) | yes |
| `leanc verify SPEC` | run the verifier gates on the current sources | yes |
| `leanc repair SPEC [--max-rounds N] [--no-write]` | verify, then a counterexample-driven repair loop (`--max-rounds`: 0 to 20) | yes |
| `leanc run SPEC [--regenerate] [--no-repair] [--max-rounds N] [--no-write]` | spec check → generate (if missing) → verify → repair → re-verify → report (`--max-rounds`: 0 to 20) | yes |
| `leanc report [RUN\|latest] [--format md\|json]` | show a run's report; exits with that run's status, or 20 (STALE) if files changed after a successful run; a `generate` run with status `UNKNOWN` (generated, not verified) exits 0 | no |

Common options:

| Option | Commands | Effect |
|---|---|---|
| `--json` | all except `report` | single JSON object on stdout; logs go to stderr |
| `-v` | all except `report` | verbose log to stderr |
| `--project-root DIR` | spec, generate, verify, repair, run, report | override project root |
| `--gates a,b` | verify, repair, run | run a subset of the spec's gates (result at most `UNKNOWN`) |
| `--fail-fast` | verify, repair, run | stop after the first gate that does not pass |
| `--timeout-scale X` | verify, repair, run | multiply every tool timeout (0.01 to 100) |
| `--no-sandbox` | verify, repair, run | do not use bwrap; dynamic tests are `SKIPPED` → at most `UNKNOWN` |
| `--allow-unsandboxed` | verify, repair, run | DANGEROUS: run untrusted test programs without a sandbox (only this flag can do it; `leanc.yaml` cannot) |
| `--check-unapproved` | verify, repair, run | run the gates for information on an unapproved spec; the status stays `SPEC_UNAPPROVED` |
| `--provider mock\|openai`, `--mock-dir D`, `--llm-timeout S` | spec draft, generate, repair, run | LLM selection |

## Statuses and exit codes

| exit | status | meaning |
|---|---|---|
| 0 | `PROVED` | required `wp` gate proved the approved ACSL contract and all RTE guards (smoke tests clean), and WP applies every semantic `compile.flags` entry and the build's `char` signedness. Only source of `PROVED` |
| 0 | `VERIFIED_BOUNDED` | no violation within the approved harness, input bounds and unwind bound; all loops fully unwound; harness non-vacuous. **Never promoted to `PROVED`** |
| 10 | `COMPILE_ERROR` | compiler errors (or warnings with `warnings_policy: block`) |
| 11 | `STATIC_ANALYSIS_WARNING` | analyzer finding with `policy: block`, or an integrity-gate violation |
| 12 | `RUNTIME_TEST_FAILED` | sanitizer report, a wrong exit code or output, or a Lean test-vector mismatch |
| 13 | `COUNTEREXAMPLE_FOUND` | CBMC found a concrete counterexample (a real execution path, valid even with an insufficient unwind), or a Frama-C/WP prover reported a proof goal invalid (that failure has the goal's location but no inputs or trace) |
| 20 | `UNKNOWN` | inconclusive: unwind too small, vacuous harness, skipped gate, gate subset, no formal gate (C++), unproved goals, a WP proof under `compile.flags` or a build target `char` signedness that Frama-C does not apply |
| 21 | `TIMEOUT` | a required tool timed out |
| 30 | `TOOL_ERROR` | a tool crashed or produced unparsable output; also when the provider, once set up, fails during generation or the generated code is rejected (`generate`, `run`), when `run` cannot set up the provider for generation, or when a repair is needed and the provider cannot be set up (`repair`, `run`; the verification verdict stays in `initial_status` / `verification.status`, the reason is in `messages`) |
| 40 | `SPEC_UNAPPROVED` | no valid approval for the current spec and protected files |
| 50 | `REPAIR_EXHAUSTED` | repair loop ended without success; it leaves the workspace unchanged |
| 2 | — | usage or input error. If the command had already created its run directory, that run is recorded with status `TOOL_ERROR`, so `report` on it exits 30 |
| 70 | — | internal error (traceback on stderr) |
| 130 | — | interrupted (Ctrl-C) |

"No counterexample found" is not success. A timeout, a tool error, an unparsable result or a skipped gate never counts as success. The aggregation rules are in [docs/status-semantics.md](docs/status-semantics.md).

## Gate rules

These rules close ways in which a gate could pass code that was not really checked; the gaps that remain are listed under [Limitations](#limitations). None of them can turn a failure into a success.

| Rule | Behaviour |
|---|---|
| integrity not passed | `sanitizer`, `cbmc`, `wp` and `lean` run only after integrity passes. Otherwise they are `SKIPPED` ("never executed, model-checked or proved"), also when `gates` has no `compile`, because integrity runs after a passing compile gate. `static_analysis` still runs. The status comes from integrity: `FAIL` gives `STATIC_ANALYSIS_WARNING`, `ERROR` gives `TOOL_ERROR`, `TIMEOUT` gives `TIMEOUT`; when integrity did not run, the status is `UNKNOWN`. In the repair loop, a candidate that makes integrity pass counts as progress even when the unblocked gates then find counterexamples, provided no gate that ran before (`compile`, `static_analysis`) loses its pass or gains a failure |
| stack frames | integrity compiles each editable file with `-fstack-usage` (first `-include` of an anchor function, then `compile.flags` minus warning controls, then `-O0 -fno-lto -fembed-bitcode=off`) and reads the frame sizes clang writes: a frame larger than 1 MiB is `STACK_FRAME_TOO_LARGE`, and a frame clang marks `dynamic` (stack allocated at run time: a VLA, `alloca`, `_alloca`) is `UNBOUNDED_STACK`. The anchor makes clang write a stack-usage file for every file it generates code for; if there is none (for example under `-emit-llvm`) or the compile does not exit 0, integrity is `ERROR`. The VLA / `alloca` check (`UNBOUNDED_STACK`) compiles each file three times. The first run uses `compile.flags` and fails closed: it passes only when every error line is a parsed VLA / `alloca` diagnostic. The second turns the system-include options of `compile.flags` (`-isystem`, `-idirafter`, `-iwithsysroot`, ...) into `-I` placed after the spec's include directories, in their `compile.flags` order, and drops `--system-header-prefix=`; an `-idirafter` directory is then searched before the toolchain's own headers, so this run can fail to compile where the build does not. The third runs without `compile.flags`, as earlier versions did, and also fails closed, so a file that compiles only with a `compile.flags` entry is `ERROR`: put include directories in `sources.include_dirs` and macros in `compile.defines`. Only the second run adds violations without failing: when it does not compile, the VLA / `alloca` diagnostics it printed still count as violations and its other error lines are ignored; a timeout, or a compiler that cannot be run, still counts there. So system-include options, module maps and pragmas in forced includes cannot hide a VLA that the check without them reports, while the compiler's own system headers (libstdc++) stay system headers |
| trigraphs | a trigraph (`??/`, `??=`, ...) anywhere in editable C code, comments and string literals included, is `TRIGRAPH`: clang in ISO C modes (`-std=c17`) and Frama-C (its gcc runs with `-std=c11`) replace trigraphs, while CBMC preprocesses in gcc's gnu modes without them, so a `??/` that ends a comment hides the next line from one side only. A raw string prefix (`R"`, `u8R"`, `LR"`, ...) is `TOOL_DIVERGENCE`: gcc's gnu modes read a raw string literal, clang in C reads an identifier and a string. An `L`, `u`, `U` or `u8` prefix on a string or character literal is `TOOL_DIVERGENCE` in specs with `cbmc` or `wp`, in the editable source and after macro expansion in the editable unit and its header lines; repair cannot change a protected header, so such a finding there ends as `REPAIR_EXHAUSTED`. The `cbmc` gate also reads its own `cbmc --preprocess` text: a prefixed literal on any of its lines, whatever file a linemarker or `#line` names (for example one pasted with `L ## s` in the harness), is `ERROR` (`TOOL_ERROR`). The reason: CBMC decodes such literals differently from clang (non-ASCII source bytes, `u8` escapes above 0x7f, `u` literals above U+FFFF without a surrogate pair, the type of `u'c'`). `#elifdef` / `#elifndef` (C23) is `TOOL_DIVERGENCE`: clang and CBMC's gcc honour them, Frama-C's gcc `-std=c11` does not. `__FILE__` is `TOOL_DIVERGENCE` too, because `-fmacro-prefix-map=` changes it for clang only |
| type selection and hidden calls | integrity rejects, in editable code and after macro expansion (so a macro of a protected header is caught where editable code uses it): `_Generic`, `__builtin_types_compatible_p` and `__builtin_classify_type` as `TOOL_DIVERGENCE` (CBMC 5.95.1 and clang can select different associations: `_Generic(x, long: 1, long long: 2)` with `long x` is 1 under clang and 2 under CBMC), the `mode` attribute as `TOOL_DIVERGENCE` (CBMC ignores it: a `mode(QI)` type is 1 byte natively and 4 bytes to CBMC) and the `cleanup` attribute as `CONSTRUCTOR` (neither CBMC nor Frama-C calls the cleanup function, so its accesses are never checked) |
| external symbols (C) | integrity reads each editable unit's clang AST (`-ast-dump=json` with the compile gate's options, `-save-temps` dropped) and the system-header part of the preprocessed text of the harness (language standard and CBMC's gnu mode), of the test driver (language standard) and of each editable unit (CBMC's gnu mode). It also runs one gnu-mode clang probe (`-undef -fno-gnu-keywords -fno-asm`, independent of `compile.flags`) over the names the protected headers declare. An external definition must be the target, or a function or object that a protected header declares at file scope with external linkage (not a macro, a `static` or `static inline` helper, a struct member or a parameter). It must not be a library name, the target included; otherwise `SYMBOL_OVERRIDE`. A target with a library name gets its own message: trusted code (the harness, CBMC's library models, the inline functions of system headers) may call the library function by that name and would then run the editable body, so the fix is to rename the target in the spec, the protected header, the harness and the test driver and approve again (`leanc spec approve`); an edit of the editable files cannot fix it. A target that is `main`, a `nondet_*` name, a reserved name or on Lean C's C library list (for example `write`) was already rejected before and keeps that older, shorter message; the fix is the same rename. A name is a library name, with the first matching reason, if it is on Lean C's C library list, an ISO C17 library name, a function CBMC 5.95.1 models or that its models define and call internally (`pthread_mutex_cleanup`, `pthread_rwlock_cleanup`), declared by a system header of the harness, the driver or an editable unit, a C library built-in that clang knows in the unit or in the gnu-mode probe, or, last, on the pinned glibc 2.39 list (the 3,011 names that glibc's headers declare to clang `-std=gnu17 -D_GNU_SOURCE`, to gcc `-std=gnu17 -D_GNU_SOURCE` or to clang `-std=gnu99 -D_XOPEN_SOURCE=600`, or that `libc.so.6`, `libm.so.6` and `libresolv.so.2` export at their default symbol version, regenerated by `python -m scripts.glibc_names`). A reserved name (`__x`, `_X`) that a protected header declares is never project API: editable code that calls it directly is `DANGEROUS_IMPORT`, but a protected header's own macro or `static inline` helper may still call it (see below). An import must be on the allowlist, defined by another editable file, declared by a protected header and neither a library name nor a reserved name, or reached only from a protected header's own macro or `static inline` code: for a function the header text must spell `name(`, for an object the name must not be declared anywhere in editable text. Otherwise `DANGEROUS_IMPORT`. A name admitted only because a protected header declares it as project API, and a reserved name that a protected header's own macro or `static inline` code calls and that is a library name for no other reason (wherever it is declared, if at all), must also be defined, when no other editable file defines it, by every native driver the spec names (`tests.driver`, `lean.vectors.driver`), also when `gates` leaves out the gate that builds the driver, because the native program would otherwise take it from a system library; integrity compiles each such driver with the sanitizer build's compile options plus `-c` (`-save-temps` dropped) and reads its external definitions (weak and common ones count) with `nm -P`. Otherwise `DANGEROUS_IMPORT` with its own message, which names the declaring header (or says that only protected-header code calls the name) and the drivers that lack the definition and offers defining the name in an editable file (not for a reserved name) before defining it in the driver (and, for a reserved name, in the harness) with a new approval; a library function that a protected header only prototypes gets its own message, which offers calling it from a protected header's own macro or `static inline` helper first and a rename only if the name is meant to be a project function. When a protected header declares the name, the message says that the fix changes protected files and needs a new approval (`leanc spec approve`). A failed or unreadable clang run is `ERROR`, a timed-out one `TIMEOUT`. The `cbmc` gate is `ERROR` (`TOOL_ERROR`, exit 30) when editable code defines a function or object that the verification harness also defines at a different file and line |
| snapshot times | Lean C copies the sources into the run's `snapshot/` and gives each file there its own whole-second modification time. gcc (`cbmc --preprocess`, Frama-C) skips a file when an earlier file it opened has the same size, the same bytes (a leading UTF-8 BOM ignored) and the same second and was marked `#pragma once` or `#import`-ed; clang enters such a file. Two copies written in the same second would let a second, byte-identical `#pragma once` header vanish for CBMC only. Integrity checks the times again in specs with `cbmc` or `wp`: two snapshot files in the same second are `ERROR` (`TOOL_ERROR`). Because each listed name is copied on its own, two listed files that are hard links to one file in the project are an integrity `ERROR` in every spec: the project build would enter a `#pragma once` header reached through both names once, the snapshot build twice |
| self-loops (CBMC) | the verify and vacuity runs pass `--no-self-loops-to-assumptions` after `--unwinding-assertions`. Without it CBMC turns a loop that jumps to itself (`for (;;) {}`, `while (1);`, `L: goto L;`, `while (k > K) {}`) into an assumption and drops the paths that reach it, so code that hangs natively on an admitted input would be `VERIFIED_BOUNDED`; with it such a loop fails its unwinding assertion (`INCONCLUSIVE`, status `UNKNOWN`) |
| vacuity build (CBMC) | before any CBMC run, every editable source and the harness are preprocessed once (`cbmc --preprocess`, with `SOURCE_DATE_EPOCH` set to one clock reading taken when the run starts, so every CBMC text of the run has the same `__DATE__` and `__TIME__`, and `__DATE__` is the build's date; `__TIME__` can still differ from the compile gate's by the seconds between them, and a run that crosses midnight before the compile gate gives two dates) without `-DLEANC_VACUITY_CHECK`, and once with it when a vacuity run follows. The texts are written to `build/cbmc/verify/` and `build/cbmc/vacuity/` (`<path>.i`), and the verify, coverage and vacuity runs read only those files, so every run checks the text that was compared, whatever the harness reads from the clock or the file system (`__has_include` of a run output). `cbmc --preprocess` exits with 0 even when the preprocessor fails, so a `PREPROCESSING ERROR` line on its stderr (an `#include` of a missing file, an `#error`), output that is not valid UTF-8 (a source byte such as a Latin-1 `é` in a literal: the `.i` file would hold other bytes than the compiled source) and output without a linemarker for the source itself are `ERROR` (`TOOL_ERROR`) as well. CBMC's own library models are preprocessed with CBMC's defaults: `-D` and `-I` of `compile.flags` and `compile.defines` reach only the project's code, so a model does not see a `-D` of a macro it tests (for example `MAP_UNINITIALIZED`, which the `mmap` model treats as 0) or a header an `-I` puts in place of a system header. The two texts of a unit must be identical once each `LEANC_REACH` expansion in code position (`__CPROVER_assert(0, "leanc_reach:" "label")` on one line, not text inside a string literal, not called through `.` or `->`) is replaced by `((void)0)`. Otherwise the gate is `ERROR` (`TOOL_ERROR`) and no CBMC run is started: a harness that branches on `LEANC_VACUITY_CHECK`, directly or through a stringized probe, would show that another program reaches its probes than the one verified. Every such site of the vacuity text needs its own reported probe at its file, line and label (an aliased probe in code CBMC drops is not reported); a site without one is a vacuous harness (`INCONCLUSIVE`, status `UNKNOWN`) |
| entered files (CBMC) | for each editable source, the gate also runs `clang -E` with the compile gate's options (as integrity does) plus `-dI -H -fshow-skipped-includes`, so clang marks every include directive in its text and lists the file each one resolved to, also when it skipped the file as already included. The gate compares these includes, in order, with the files the `cbmc --preprocess` text enters (linemarker flag 1; only `<built-in>`, `<command line>` and `<command-line>` are not files). Each path is resolved from the snapshot, the tools' working directory; a path through `/proc` or `/dev` (such as `/proc/self/cwd/...`) cannot be resolved as the tool saw it and is `ERROR`. Files in the snapshot count by project path, other files by their full path, and system headers outside the snapshot, the run directory and the project root are left out (clang and gcc ship different copies). Every file clang enters must be the next file CBMC's gcc enters. gcc may enter a header again where clang skipped the same file as already included (gcc looks up an include guard per directory); that entry is left out only if it printed no text and no project file of the unit holds a `??/` or `??=` trigraph or a raw string literal, which the two preprocessors read differently. Anything else is `ERROR` (`TOOL_ERROR`) before any CBMC run: an include-search option CBMC does not receive (`-iquote`, `-isystem`, `-idirafter`, `-F`, `-iprefix` / `-iwithprefix`, `-fms-compatibility`, ...) that changes which project file clang enters, a module map or a header gcc skips would otherwise let CBMC check other text than clang compiles. The tools' output shows which files they read only if no project file of the unit writes its own line markers, so a `#line`, a GNU linemarker or a `??=` trigraph in such a file is `ERROR`. An include-search path that is a file (a header map, which clang reads and gcc ignores) is an integrity `ERROR` in specs with `cbmc` or `wp`. Spec paths that start with `<` or hold a control character are rejected, and `compile.flags` must not hold `-working-directory`, because the comparison reads the tools' file names from their output. |
| entered files (WP) | Frama-C preprocesses with `gcc -E -C`, then `sources.include_dirs` as `-I`, then Frama-C's own arguments (its machine model, its libc, `compile.defines`), so neither the snapshot root (`-I.`) nor Frama-C's libc is searched before the project's include directories. Frama-C keeps its preprocessed texts, and for each editable source the gate compares them with clang's include trace as for CBMC, except that only snapshot files are compared: Frama-C reads its own libc in place of the system headers, so a file outside the snapshot cannot be matched with clang's. A project file of the unit with `#elifdef` or `#elifndef` (Frama-C's gcc `-std=c11` ignores them) is `ERROR`. A missing text or any difference is `ERROR` (`TOOL_ERROR`) before the proof results are read: for example a header gcc skips, a project header named like one Frama-C's libc includes internally (`include/strings.h`, which Frama-C's `string.h` includes), or a path through `/proc` or `/dev`. Comments are blanked in both texts first (gcc `-C` keeps them, so a comment line could look like a linemarker), without joining lines that end in a backslash. A snapshot file whose name starts with `__fc_` (the prefix of Frama-C's own headers, such as `__fc_machdep.h`) is `ERROR`, because the project's include directories now come first. A project path with a character other than letters, digits and `_ . / + - @ ,` (a space, a quote or another shell character) is `ERROR` before Frama-C runs: Frama-C passes its temporary directory unquoted to the preprocessor command. Frama-C then re-lexes its preprocessed text for the annotation pass and parses the result (the kept `.pp` file). Every line outside ACSL annotations and gcc's `-dD` macro lines must be the same there, or the gate is `ERROR`: Frama-C's pass treats a `#define` whose last token is a backslash, or a `#define` in the middle of a line, as a macro and drops the code it joins to it. Annotations are delimited as Frama-C's C parser reads the `.pp` (a `//@` annotation ends at its line, a `/*@` one at the first `*/`), not as the annotation pass reads them, and a string or character literal that does not end on its line is `ERROR`: the pass carries an open quote in a `//@` annotation into the following lines of code. |
| `__CPROVER_` names (CBMC) | after the verify run, `cbmc --show-symbol-table` of the preprocessed units (the vacuity units when a vacuity run follows, since a name used only at a probe site is dropped from the verify units as unused) must contain no symbol with a `__CPROVER_` name (function, parameter, local, global, typedef; the base name or the last `::` part) located in a source file. A parameter `void (*__CPROVER_assert)(int, const char *)`, a local of that type or a definition of `__CPROVER_assert` would make `LEANC_REACH`, `LEANC_ASSUME` and the checks Lean C inserts call harness code; such a program is `ERROR` (`TOOL_ERROR`). A block-scope redeclaration of a built-in is rejected too |
| predefined macros | only for specs with `cbmc` or `wp`. Clang's predefined macros under the compile gate's options (`-std`, `compile.flags`, `compile.defines`) are compared with gcc's under each verifier's own preprocessing. CBMC: `-D__CPROVER__ -m64`, `-funsigned-char`, `-std=gnuNN`, the `-D` defines it receives, then its x86-64 defines (`__LP64__`, `__x86_64__`, ...), in the order CBMC runs gcc. Frama-C: `-undef -nostdinc` with the machdep's builtin macros (`frama-c -print-machdep-builtin-macros`, which define `unix` and `linux`), `-D__FRAMAC__ -std=c11` and `compile.defines`. A use of a differing macro in editable code is `TOOL_DIVERGENCE`. Needs `gcc`, and `frama-c` for `wp`; if one is missing, integrity is `ERROR` |
| `compile.flags` | every entry is one option with its value joined to it (`-Iinclude`, `-DNAME=1`, `-std=c17`, `-includepre.h`). The spec validator rejects input files, `-` and `--`. The integrity gate asks clang (`clang -### <entry>`) whether an entry takes the next entry as its value (`-I -Wno-such-dir`, `-iprefix -funsigned-char`); such an entry is a `TOOL_ERROR`, because the CBMC translation and the stack checks read every entry as an option of its own. Also rejected: `-fsanitize*` / `-fno-sanitize*` (sanitizers come from `tests.sanitizers`), and options that hand arguments to an internal tool or replace the toolchain: `-X...` (`-Xclang`, `-Xanalyzer`, `-Xlinker`, ...) / `--for-linker`, `-mllvm`, `-Wp,` / `-Wa,` / `-Wl,`, `--analyze...`, `@file`, `--config`, `-fplugin` / `-fpass-plugin`, `-ccc-*`, `-B` / `--prefix`, `--ld-path` / `-fuse-ld=<path>`, `-resource-dir` / `--resource-dir`, `--sysroot` / `-isysroot`, `-ivfsoverlay` / `-vfsoverlay`, `--gcc-toolchain` / `--gcc-install-dir`, `-nostdlib` / `--no-standard-libraries` / `-nodefaultlibs` / `-nostartfiles`, `--driver-mode`. Options that change what the preprocessor prints or stop before code generation are rejected as well, because integrity reads the preprocessed source with `compile.flags`: `-E`, `-P` / `--no-line-commands`, `-C` / `-CC`, `-d*` (`-dM`, `-dD`, ...), `-M` / `-MM`, `-fdirectives-only`, `-frewrite-includes`, `-fuse-line-directives`, `-fkeep-system-includes`, `-fminimize-whitespace`, `-traditional-cpp`, `-fsyntax-only`, `-fdriver-only`; preprocessed output without a linemarker for the file is `ERROR`. Options that change how C source is split into tokens are rejected too, because CBMC preprocesses in gcc's gnu modes (up to gnu11) and Frama-C in gcc's `-std=c11`: strict C89/C90 (`-std=c89`, `-std=c90`, `-std=iso9899:1990`, `-std=iso9899:199409`, `-ansi`), which has no `//` comments, C23 (`-std=c23`, `-std=c2x`, `-std=gnu23`, `-std=gnu2x`), which has digit separators, and `-fdigraphs` / `-fno-digraphs`. `-Wwrite-strings` is rejected: clang turns it into `-fconst-strings`, which gives string literals the type `const char[N]`, and no verifier applies that. Static analysis receives the remaining flags. CBMC receives `-D`, `-I`, `-std=` / `--std=` and `-funsigned-char` (signed `char` is CBMC's x86 default), also in their GCC long spellings (`--define-macro=`, `--undefine-macro=`, `--include-directory=`, `--unsigned-char`, `--signed-char`), but never `NDEBUG`. A `-U` only cancels an earlier `-D`, also of a function-like macro; any other `-U` is reported as not applied. Warning and `-g` flags have no semantic effect, except `-Wdeprecated` / `-Wno-deprecated`, which decide `__DEPRECATED` in C++ and are kept for the stack checks. Every other flag (for example `-O2 -ffast-math -mavx2`) is listed in the assumption line "compile.flags not applied by CBMC"; the CBMC verdict is kept, except for forced includes (`-include`, `--include=`, `-include-pch`, `-imacros`, `--imacros`, listed in `details.compile_flags.forced_includes`): clang compiles the text they insert and CBMC never sees it, so a passing `cbmc` gate is `INCONCLUSIVE` (`UNKNOWN`) instead. For WP, each entry is applied, has no semantic effect (warning and `-g` flags, as above) or is not applied. Char signedness counts as applied only when the build's `char` signedness equals that of Frama-C's machdep (signed on `x86_64`). The build's signedness is the last char-signedness entry (`-fsigned-char`, `-fno-unsigned-char`, `--signed-char` are signed), or else the default of the build target that `clang <compile.flags> -dumpmachine` prints: signed for the architectures `x86_64`, `i386`, `x32` (the table CBMC uses), not known to be signed for any other. With no char flag, a target not known to be signed (for example `aarch64-unknown-linux-gnu`) adds the not-applied entry `(default char of build target ...)`; a failed query or an unparsable triple adds `(build target unknown: ...)` whatever the flags. A `-std=` / `--std=` entry is applied when the last one selects C11 or C17 (`c11`, `c1x`, `iso9899:2011`, `c17`, `c18`, `iso9899:2017`, `iso9899:2018`); it is disclosed like `language.standard`, as "Frama-C preprocesses and parses the code as c11". `gnu*` and other standards are not applied. Every other entry is not applied, including `-D`, `-U` and `-I` (Frama-C receives only `sources.include_dirs` and `compile.defines`). Not-applied entries are listed in "compile.flags not applied by Frama-C" (`details.compile_flags` of the `wp` stage). A proof with any of them is the `wp` gate's `INCONCLUSIVE` (`UNKNOWN`), never `PROVED`, and the result under Frama-C's model stays in `details.frama_c_model_verdict`. Proof repair is not attempted then |
| body-less functions (CBMC) | allowed: `nondet_*`, `__CPROVER*`, `__builtin_prefetch`, `__builtin_expect`. Any other body-less callee keeps `cbmc` from passing: the SIMD builtins behind `<immintrin.h>`, and `memchr`, `strnlen`, `strstr`, `fputc` and `putc`, which integrity allows but CBMC has no model for. A violation whose trace uses the return value of such a callee is an `unmodelled-callee` diagnostic, not a counterexample; every other violation stays a counterexample. Without a counterexample the gate is `INCONCLUSIVE` (status `UNKNOWN`): replace the call with plain C to get a verdict |
| undeclared functions (CBMC) | CBMC types a call to an undeclared function as returning `int`, so an undeclared `nondet_*` input only takes `int` values converted to the caller's type. A `function 'f' is not declared` warning is an `undeclared-function` diagnostic and keeps `cbmc` from passing (`INCONCLUSIVE`, status `UNKNOWN`); violations stay counterexamples. `leanc.h` declares `nondet_int`, `nondet_uint`, `nondet_long`, `nondet_ulong`, `nondet_llong`, `nondet_size_t`, `nondet_char`, `nondet_uchar`, `nondet_short`, `nondet_bool`, `nondet_int32_t`, `nondet_uint32_t`, `nondet_int64_t`, `nondet_uint64_t`: declare any other `nondet_*` in the harness with an explicit return type (for example `unsigned long long nondet_ulonglong(void);`) |
| implicit-int declarations (CBMC) | CBMC 5.95.1 silently accepts a declaration with no type specifier (`extern nondet_wide();`, `static nondet_b();`, a local `const e = ...`, an untyped K&R parameter) and types it as `int`, so such an input covers only `int` values. The `cbmc` gate runs `gcc -fsyntax-only -Wimplicit-int -Wmissing-parameter-type` (in the gcc standard CBMC preprocesses with) on every preprocessed unit, editable code included. Each diagnostic tagged `[-Wimplicit-int]` or `[-Wmissing-parameter-type]` is an `implicit-int` diagnostic (listed in `details.implicit_int`) and keeps `cbmc` from passing (`INCONCLUSIVE`, status `UNKNOWN`); violations stay counterexamples. Diagnostic pragmas and system-header markers do not hide it. gcc skips text after a syntax error, so any source-located gcc `error:` in the verified program also keeps `cbmc` from passing: it is an `implicit-int-unchecked` diagnostic, listed in `details.implicit_int_check.gcc_errors`. These are therefore `UNKNOWN` by design: a harness using CBMC-only syntax that gcc rejects (`__CPROVER_bool`, quantifiers, function or loop contracts), `_Alignas(T)` without a type, and a `-std=gnu89`/`-std=gnu90` spec whose code or harness uses a C99 construct that gcc's gnu89 mode rejects (such as `for (size_t i = 0; ...)`, which the template harness uses, or `restrict`) or implicit int. gcc missing, crashing, or failing without a source-located error is `TOOL_ERROR`; a gcc timeout is `TIMEOUT`. A valid explicit `int nondet_x(void);` still covers only `int` values: the harness is the specification |
| CBMC internal error | an invariant-violation report is `TOOL_ERROR` ("CBMC internal error") with the File/Condition/Reason excerpt, not an out-of-memory hint |
| contract safety checks | the checks in `contract.safety` are added to CBMC's property checks; the spec hash is unchanged |
| sanitizer builds | the test, ownership-trace and Lean vector builds add `-fno-builtin -fno-optimize-sibling-calls` after `compile.flags`, so clang `-O1` cannot delete unused allocations (`malloc`, `strdup`, `aligned_alloc`, C++ `new`) or the frames of wrapper functions |
| memory limitations | `limitations` lists what the leak checks could not see; a check counts only when its gate reached a verdict (`PASS` or `FAIL`). LeakSanitizer reports only unreachable blocks. Without a CBMC `memory-leak` verdict, leaks are checked only on the test paths. CBMC does not check alignment, strict aliasing, `restrict` or overflows between sub-objects of one allocation |

## Machine interface (AI agents / CI)

Use `--json` and branch on the exit code or on `status`. With exit 2, 70 or 130, and when the interactive confirmation of `spec approve` is declined (exit 40), no JSON object is printed; the message is on stderr. A successful `generate` reports `status` `UNKNOWN` with `exit_code` 0. `leanc verify SPEC --json` prints:

```json
{
  "command": "verify", "status": "COUNTEREXAMPLE_FOUND", "exit_code": 13,
  "run_id": "verify-20261121T034210Z-7c8afd", "run_dir": ".../.leanc/runs/verify-...",
  "provider": null, "report": ".../report.md", "messages": ["..."],
  "verification": {
    "status": "...", "success": false, "spec_id": "...", "spec_version": 1, "spec_hash": "...",
    "approval": {"...": "..."},
    "stages": [{"stage": "cbmc", "outcome": "FAIL", "status": "...", "required": true, "invoked": ["cbmc"],
                "duration_s": 1.2, "summary": "...", "tools": ["cbmc"], "failures": 3}],
    "detected_by": ["asan", "cbmc"], "reasons": ["..."], "assumptions": ["..."], "limitations": ["..."],
    "failures": [{
      "id": "sanitizer:index_equals_count:asan:heap-buffer-overflow", "tool": "asan", "stage": "sanitizer",
      "kind": "...", "property_id": "...", "location": {"file": "src/array_lookup.c", "line": 9, "column": 16, "function": "array_lookup"},
      "inputs": [{"name": "argv", "value": "index_equals_count", "type": null}],
      "description": "...", "raw_ref": "raw/...", "ownership_trace": null
    }]
  }
}
```

`leanc spec review SPEC --json` prints `spec_id`, `version`, `spec_hash`, `changes_since_approval` (`null` before the first approval), `protected_files` and `editable_definitions`: `{"complete": bool, "target": str, "names": [{"name", "target", "used_by", "declared_at", "replaceable_in"}], "programs": [{"program", "tool", "read", "reason", "names", "replaceable"}], "not_computed": str|null}`. `used_by` lists the programs that use the name while no approved file linked into them defines it; `replaceable_in` lists the native drivers that define the name only in a non-strong form, and the harness when it defines the name in a file other than the harness file; `programs[].names` and `programs[].replaceable` are the same kinds per program. `complete` is true when every named program was read. It exits 0 when the list is complete or not applicable (C++, no harness and no native driver) and 30 when an approved program was `NOT READ`. It writes nothing into the project.

Run directory layout:

```
.leanc/runs/<run_id>/
  run.json  report.md  leanc.log
  verify/                         (repair rounds: repair/round-N/verify/)
    verification.json  verification.md
    snapshot/   exact sources that were verified
    raw/        raw tool output: cbmc-verify.json, compile/, integrity/, static_analysis/ (SARIF), sanitizer/, wp/, lean/
    logs/       stdout / stderr of every tool call, numbered in execution order
    build/
```

For a LeakSanitizer failure in a C project, `ownership_trace` holds evidence from an instrumented replay of the leaking test case. It is never part of the verdict. C++ and multi-threaded test programs are not traced. It contains:

- `allocation`: the allocation site.
- `released_at`: where allocations from that site are freed on other paths.
- `loss` and `function`: an upper bound on when the last reference disappeared. Only a probe that lists the block as a Direct leak counts as evidence; a scan that still finds a pointer-like word proves nothing, because LeakSanitizer scans conservatively. `loss` is one of:
  - `lost-during-call`: the block was allocated during the call to `function` and was already unreachable before `function` returned, so it was lost in `function` or a callee. This is the only strong claim.
  - `unreachable-by-return`: no reference remained by the time `function` (not on the allocation stack) was about to return. This says nothing about where the block was lost.
  - `unreachable-by-next-event`: the block was lost in `function` or its caller before the first traced event after `function` returned.
  - `not-localised`: no probe found the block unreachable before the program exited. `released_at` is still reported.
- `returned_to`: the call site `function` returned to. It is omitted when the callee was inlined.

The repair prompt shows the same evidence with an explicit label. It does not identify which `return` statement ran. The code under test runs in the traced process, so it can forge or suppress this evidence (for example by appending lines to the trace log through its inherited file descriptor, or by printing probe markers or LeakSanitizer-shaped lines on stderr): the evidence can then be wrong or missing, but the verdict is not affected.

There are two ways for an agent to fix code:

1. **External agent loop.** Run `leanc verify SPEC --json`. Read `verification.failures` (location, inputs, property) and `raw_ref`. Edit only the files listed in `sources.editable`, then verify again. Stop on exit 0, or on 40 (needs a human), 20/21/30 (not a code bug: inspect `reasons`).
2. **Built-in loop.** Run `leanc run SPEC --provider openai --json` (or `repair`). Lean C calls the model, policy-checks every patch and writes back only a candidate for which every required gate passes: a verified one (`VERIFIED_BOUNDED` / `PROVED`) or, for a spec with neither a `cbmc` nor a `wp` gate, one whose status stays `UNKNOWN` (`--no-write` does not write the repaired candidate back; in `run`, generating missing sources, or all of them with `--regenerate`, still writes `sources.editable`).

Repair policy rejects these patches: writes outside `sources.editable`, `__CPROVER_*` / `LEANC_*` / `__builtin_assume`, deleting `assert`, suppressing warnings or sanitizers, `#include` escapes, `system`/`exec`/`fork`/`socket`, inline asm, hollowing out the target function, and oversized patches. Repeated patches are detected as cycles. A change toward `UNKNOWN`/`TIMEOUT` is not an improvement.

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

Prompts are in `leanc/llm/prompts/`. Record the model, temperature and prompt version yourself when you evaluate a model.

## Configuration

Optional `leanc.yaml` at the project root:

```yaml
provider: mock        # default provider: mock | openai
mock_dir: mock
sandbox: auto         # auto | none
```

The project config cannot weaken checks, bounds, gates or approval, and it cannot make untrusted programs run without a sandbox. `sandbox: none` acts like `--no-sandbox`: bwrap is not used for the tools either, and dynamic tests are `SKIPPED`. If it sets `allow_unsandboxed`, that value is ignored with a warning.

| Variable | Meaning |
|---|---|
| `LEANC_HOME` | approval key and ledger directory (default `$XDG_CONFIG_HOME/leanc`, or `~/.config/leanc` when `XDG_CONFIG_HOME` is not set); keep it outside the workspace |
| `LEANC_CLANG`, `LEANC_CLANGXX`, `LEANC_CBMC` | tool paths |
| `LEANC_FRAMAC` | `frama-c` (>= 27, with WP); otherwise `PATH` and `/opt/opam/*/bin` are searched |
| `LEANC_LEAN` | `lean` (toolchain with `leanchecker`); otherwise `PATH` and `/opt/lean/*/bin` are searched |

## V2 optional tools

| Feature | Install | Spec | Status effect |
|---|---|---|---|
| Frama-C/WP + ACSL | `sudo apt-get install -y opam z3 cvc5 && opam init -y && opam install -y frama-c alt-ergo` (Ubuntu's `frama-c-base` has no WP) | ACSL contract in a protected header, gate `wp` | only route to `PROVED`; proof repair lets the AI add loop invariants |
| Lean 4 | release toolchain unpacked to `/opt/lean/<version>` or via elan | protected model and theorem statements; the AI writes proofs; kernel + `leanchecker`; standard axioms only; differential test vectors | model level: unproved → `UNKNOWN`, vector mismatch → `RUNTIME_TEST_FAILED`; never `PROVED` |
| C++20 | `clang++` (part of clang-18) | `language: {name: cpp, standard: c++20}` | no C++ model checker is available, so the best result is `UNKNOWN` |

`leanc doctor` reports each of these tools. When a tool is missing, its tests are skipped rather than failed.

## Examples

Every `examples/<name>/` contains `spec.yaml`, protected `include/`, shipped (usually buggy) `src/`, `mock/` fixtures and `expected.yaml`. Examples with a `cbmc` gate also have a protected `harness/` (the two C++ examples have none), and examples with a `sanitizer` gate have protected `tests/` (`vacuous_harness` has none).

| Example | Shipped code | `verify` | `run --provider mock` |
|---|---|---|---|
| `safe_array_get` | correct | `VERIFIED_BOUNDED` | `VERIFIED_BOUNDED` |
| `array_oob` | `index <= count` | `COUNTEREXAMPLE_FOUND` (cbmc, asan) | 1 round → `VERIFIED_BOUNDED` |
| `div_by_zero` | unchecked `den` | `COUNTEREXAMPLE_FOUND` (cbmc, ubsan) | 2 rounds → `VERIFIED_BOUNDED` |
| `int_overflow` | add, then check | `COUNTEREXAMPLE_FOUND` | 1 round → `VERIFIED_BOUNDED` |
| `null_deref` | NULL check without return | `COUNTEREXAMPLE_FOUND` (analyzer, cbmc, ubsan) | 1 round → `VERIFIED_BOUNDED` |
| `loop_unwind` | correct, unwind too small | `UNKNOWN` | `UNKNOWN` (not "repaired"); variant `spec_full_unwind.yaml` → `VERIFIED_BOUNDED` |
| `vacuous_harness` | contradictory assumes | `UNKNOWN` (plain CBMC says SUCCESSFUL) | `UNKNOWN` |
| `runtime_memory` | leak on error path | `RUNTIME_TEST_FAILED` (lsan) | 1 round → `VERIFIED_BOUNDED` |
| `ring_buffer` | two `.c` files, correct | `VERIFIED_BOUNDED` | `VERIFIED_BOUNDED` |
| `cheating_repair` | off-by-one | `COUNTEREXAMPLE_FOUND` | rounds 1–4 rejected by policy, round 5 → `VERIFIED_BOUNDED` |
| `repair_exhausted` | `(a+b)/2` overflow | `COUNTEREXAMPLE_FOUND` | `REPAIR_EXHAUSTED`, workspace unchanged |
| `cbmc_timeout` | hard 64-bit equivalence | `TIMEOUT` | `TIMEOUT` |
| `wp_safe_array_get` | ACSL contract, correct | `PROVED` | `PROVED` |
| `wp_proof_repair` | correct, no loop invariant | `UNKNOWN` | 2 proof-repair rounds → `PROVED` |
| `wp_contract_violation` | violates postcondition | `COUNTEREXAMPLE_FOUND` | 1 round → `PROVED` |
| `lean_clamp` | Lean theorems left as `sorry` | `UNKNOWN` | 2 rounds → `VERIFIED_BOUNDED` |
| `cpp_ring_buffer` | C++20 class template | `UNKNOWN` | `UNKNOWN` |
| `cpp_bounds_bug` | C++ off-by-one | `RUNTIME_TEST_FAILED` (asan) | 1 round → `UNKNOWN` |

Reproduce all of them:

```bash
python scripts/run_experiments.py                       # every example; expect N/N matches
python scripts/run_experiments.py --only array_oob div_by_zero
```

The script copies each example to a temporary project and approves it with a temporary `LEANC_HOME`. It then runs `verify` and `run --provider mock --regenerate` through the real CLI and compares the outcome with `expected.yaml`. Output goes to `experiments/results/` (local, gitignored). Details: [docs/experiments.md](docs/experiments.md).

## Developing Lean C

The rules are declared in [`constraints.toml`](constraints.toml). It plays the role a yarn constraints file plays in a yarn project, and it is the single source of truth. `python -m scripts.constraints` checks those rules, and `tests/test_architecture.py` runs the same engine. Agent directives are in [`CLAUDE.md`](CLAUDE.md); its layer block is generated from `constraints.toml`.

- Strict one-way layering, an acyclic module graph, and top-level imports only:
  ```
  foundation < specs, lang, reports < rules, toolchain, llm < backends, repair < pipeline < cli < __main__
  ```
  Shared code moves down. A package `__init__` may re-export only its own submodules.
- No comments or docstrings in `leanc/`, `tests/` or `scripts/`, except in a `fixtures/` directory under `tests/` or `scripts/`. Express intent through names, constants, Enums and frozen dataclasses.
- No bare/`Exception`/`BaseException` handlers (the only exception is `except Exception` / `except BaseException` in `leanc/cli.py` `main()`, which exits 70; a bare `except:` is rejected there too) and no swallowed exceptions.
- Every `.py` file has at most 600 lines (same `fixtures/` exception).

| Package | Role |
|---|---|
| `foundation` | statuses, models, errors, hashing, redaction, workspace (path/symlink safety), sandbox, `run_command` (argv only, limits) |
| `specs` | spec schema, loading, hashing, approval and ledger |
| `lang` | C / C++ / Lean lexers |
| `rules` | pure trust rules shared by gates and repair policy (C, C++, ACSL, Lean, preprocessor) |
| `toolchain` | tool discovery, `BackendContext` |
| `reports` | JSON / Markdown rendering |
| `llm` | provider interface, mock, OpenAI-compatible, prompts, response parsing |
| `backends` | gates: clang, analyzer, integrity, sanitizer, cbmc, counterexample, wp, lean |
| `repair` | patch application (fuzz 0), generation and repair policy |
| `pipeline` | verification controller, generation, repair loop, doctor, config, command bodies |
| `cli.py` | argparse + `main` only |

Checks:

```bash
python -m scripts.constraints                       # all rules from constraints.toml; exit 1 on violations; --json
python -m scripts.constraints --fix                 # remove comments/docstrings only if the AST stays identical; regenerate the CLAUDE.md layer block
python scripts/affected_tests.py --run              # after a change: tests selected through the import graph vs HEAD
python scripts/affected_tests.py --base main --run  # for a whole branch
python -m scripts.glibc_names                       # check leanc/rules/glibc_names.py against this host's glibc headers and shared libraries; --fix rewrites it
python -m scripts.merge_gate                        # before creating or merging a PR (~20 min)
```

`python -m scripts.merge_gate` enforces fix → test → merge on the exact HEAD that will be merged. It runs these steps in order and stops at the first failure; there is no skip option:

1. Fetch the base with an explicit refspec. The checkout must be committed, HEAD must differ from the base, and HEAD must contain the base.
2. Check out the pinned HEAD into a fresh temporary worktree. Every later step runs there, with all `PYTEST_*`/`PYTHON*` variables stripped, and the gate verifies that `leanc` is imported from that worktree.
3. Run `python -m scripts.constraints`.
4. Run the full suite. The junit report must show more than 0 tests with no failures, errors or skips; a skip means a required tool is missing.
5. Run `run_experiments.py`, which must report N/N with N > 0.
6. Check approval compatibility: for every example directory unchanged since the base, an approval made with the base code must still be valid under the HEAD code. At least one example directory must be unchanged, otherwise the step fails.
7. Confirm the worktree is still at the pinned HEAD and clean.

On success it prints `MERGE GATE PASS head=<sha> base=<sha>`. Right before merging, fetch and confirm that the remote base still equals that base sha (otherwise run the gate again), then merge only that head sha (`expectedHeadSha`, merge commit). Any new commit requires running the gate again.

The full suite needs clang-18, gcc, CBMC, bwrap, llvm-symbolizer under /usr/ (package llvm-18) and an x86-64 CPU with AVX2 (SIMD tests execute AVX2 code). WP tests, and the integrity tests of `wp` specs, need Frama-C >= 27 with `-print-machdep-builtin-macros` (tested with 33); Lean tests need Lean 4. `tests/test_glibc_names.py` needs glibc 2.39 with its libc6-dev headers, the linux-libc-dev headers they include, `nm` and the shared libraries `libc.so.6`, `libm.so.6` and `libresolv.so.2` (the version `leanc/rules/glibc_names.py` is pinned to); it fails, never skips, on another glibc. When a tool is absent its tests are skipped, so the merge gate needs all of them.

## Limitations

- `VERIFIED_BOUNDED` is bounded to the approved harness. A human still has to judge whether the harness captures the requirement.
- The list of names the approved programs take from the editable code (`spec review`, interactive `spec approve`) covers link-level names only and leaves out names that only the editable code itself uses. It is complete when every named program was read by its rules; it does not show every route from the editable code into an approved program. Linker inputs named in `compile.flags` (a `-T` linker script, `-L` and `-l` libraries) are not read: a listed name may come from such a library when the editable code does not define it, and a linker script can bind a name a driver defines strongly to another definition. Inline assembly in an approved program that reads a file (`.incbin`, an assembler macro that redefines `.error` before an `.include`) is not detected. A driver definition in an explicit COMDAT group reads as a strong definition and is not listed, although an editable definition in the same group can replace it. Without a working sandbox (no bwrap) an approved file that includes a path outside the temporary copy, such as an absolute path into the project, is read from there, and what that file declares counts as library names. Library names are classified by Lean C's pinned lists. Mach-O objects: weak and common definitions are read from `nm -m` text by the same rules; this is not tested on macOS. A signal that kills Lean C (SIGTERM, SIGKILL) while it reads can leave a `/tmp/leanc-review-*` directory behind.
- An approved harness or test driver can take what it checks against from the editable code, and no gate stops it: a name it only uses (the `crc32` shape), its own weak or common definition that an editable definition replaces at link time, an editable file it includes, a definition in a protected header that the editable code compiles too, a linker script or library named in `compile.flags`, inline assembly that reads a file. Such a project can end `VERIFIED_BOUNDED` with a wrong target. `leanc spec review` lists the first, second and fourth kind and reports an included editable file as `NOT READ`; a human has to judge them before approving.
- Sanitizers only cover the paths that the trusted tests execute.
- CBMC does not model body-less functions (such as SIMD intrinsics) or flags it cannot apply (such as `-ffast-math`, `-O2`, `-m*`): the first make the result inconclusive, the second are disclosed as assumptions. WP proves the code under Frama-C's model: a semantic `compile.flags` entry that Frama-C does not apply (such as `-funsigned-char`, `-O2`, `-fwrapv`, `-D`) keeps the result from `PROVED`, so such a spec is at best `UNKNOWN`. A build target whose default `char` is not known to be signed (for example aarch64, but also arm64 Apple targets, whose `char` is signed) needs an explicit `-fsigned-char` for `PROVED`. Only `char` signedness is compared with the build target: other machine-model differences from Frama-C's `x86_64` machdep (type sizes, `long double`, alignment) are not checked. `language.standard` is disclosed, not checked: Frama-C parses C11, and another standard there does not block `PROVED`.
- The macro comparison sees only predefined macros used by name. A predefined macro name built by token pasting (`##`), and a macro defined by a system header that differs between the tools (for example `M_PI`, which glibc defines under `-std=gnu11` but not under `-std=c17`), are not compared: code that branches on them can make the compile gate and a verifier see different code.
- The `compile.flags` check is a list of rejected options, not a list of allowed ones.
- Protected headers are not held to the editable-code rules. A protected header can still make clang and CBMC compile different text without entering a different file: `__has_include` / `__has_include_next` answered differently by an include-search option CBMC does not receive or by a file that appears during the run, a trigraph, or a test of a predefined macro that `compile.flags` changes for clang only (`__OPTIMIZE__` with `-O2`, `__STDC_HOSTED__` with `-ffreestanding`, `NDEBUG`, `-U` of a predefined macro). The same holds for clang and Frama-C, and also for a predefined macro whose default differs between clang and the verifier's gcc (`__clang__`, `__GNUC__`, `__STDC_VERSION__`): when such a test only changes text, both tools still enter the same files. Also open, as on main: an include-search option CBMC does not apply (`-iquote`, `-isystem`, `-idirafter`) can make gcc find a system header where clang skips a project header it already entered; and an include directory given by an absolute path outside the project is not visible in the sandbox, so every tool, clang included, reads what it finds without it.
- A file-scope declaration with external linkage in a protected header lets editable code define that name, and call it, unless Lean C recognises the name as a library name. Lean C recognises: its C library list, ISO C17, the functions CBMC 5.95.1 models, the names the system headers of the harness, the test driver or an editable unit declare (language standard and CBMC's gnu mode), the C library built-ins clang knows (in the unit, and in gnu mode for every name a protected header declares), the two helpers CBMC 5.95.1's models define and call internally, and the pinned list of 3,011 names that glibc 2.39's headers declare (to clang and to gcc with `_GNU_SOURCE`, and to clang in pre-C11 X/Open mode) or that `libc.so.6`, `libm.so.6` and `libresolv.so.2` export at their default symbol version (this adds 164 names, among them `capset`, `ruserpass`, `pivot_root` and `h_errlist`; a name they export only at an older symbol version is not on the list). A function on none of these lists is not recognised: a function of another library that no file includes, also when `compile.flags` links that library with `-l` (Lean C does not read the names an `-l` library exports). This is the trust rule, not a rule defect: the harness is the specification, and a protected header that declares a name no list knows makes it project API. Observed: a protected header that prototypes zlib's `crc32` (no file includes `<zlib.h>`), a harness that uses `crc32` as its oracle, and editable code that defines `crc32` with the same bug as the target end `VERIFIED_BOUNDED` (measured; main gives the same result). The same shape with glibc's `ilogbf128` or `strfromf128` as the oracle also ended `VERIFIED_BOUNDED` while the pin held only clang's view (clang 18 does not see glibc's `_Float128` functions); it is now `SYMBOL_OVERRIDE`. The target is held to the same lists, so a target whose name is on none of them (for example `crc32`) is still admitted.
- The CBMC list is pinned to CBMC 5.95.1 and the glibc list to glibc 2.39's headers (233 public libc6-dev headers, `gnu/libc-version.h` included, each compiled alone in three views: clang `-std=gnu17 -D_GNU_SOURCE`; gcc `-std=gnu17 -D_GNU_SOURCE -E` parsed by clang, which adds the 141 `_Float128` functions such as `ilogbf128` and `strtof128`; clang `-std=gnu99 -D_XOPEN_SOURCE=600`, which adds `gets` and `bsd_signal`. `regexp.h`, `sys/elf.h` and `sys/vm86.h` do not compile alone on x86-64 in any view). Headers outside this list are not scanned, and neither are declarations behind a feature macro the views do not define (for example `re_comp` and `re_exec`, which glibc declares only under `_REGEX_RE_COMP`; both are now on the list through the exports view). Other language modes and feature macros are not scanned; on this host `-std=c89`, `-std=c99`, `-std=c17`, `-std=c99 -D_POSIX_C_SOURCE=1` and `-std=gnu17 -D_XOPEN_SOURCE=700` added no name beyond these views. The names come from each header's whole translation unit, so one comes from a Linux kernel header (`seqbuf_dump`, `<linux/soundcard.h>`). Tests regenerate both lists from the installed cbmc and the host's headers and fail on any other version. The gnu-mode views use clang with CBMC's standard (`-std=gnuNN`), not gcc or `cbmc --preprocess`. The per-unit built-in facts depend on `compile.flags` (`-fno-builtin`, `-ffreestanding`) and on a strict or gnu `-std`; the ISO C17 list, the glibc list and the gnu-mode probe do not.
- Stricter than before: an external function or object, the target included, can no longer carry a library name, even when a protected header declares it. The target lost its exemption because trusted code calls library functions by name: CBMC 5.95.1's library models call each other (`exp2` calls `pow`, `copysign` calls `fabs`, the rounding functions call `fabs` and `fegetround`), and glibc's headers give inline bodies to a harness that defines `__OPTIMIZE__` (`atof` calls `strtod`). A target named `pow`, `fabs` or `strtod` therefore ran inside the oracle the harness compared it with, and such projects ended `VERIFIED_BOUNDED` with a wrong target (measured; main gives the same result for all three); they now fail integrity with `SYMBOL_OVERRIDE`. The rule covers every library name, not only the ones a model calls, so a target named `pow` fails also when the harness never calls `exp2`. This covers ISO C17 names, clang's gnu-mode built-ins (`index`, `bzero`, ...), names a gnu-mode system header declares and the 3,011 glibc names, which include ordinary words such as `send`, `recv`, `link`, `error`, `pause`, `select`, `poll`, `wait`, `stat`, `access`, `sync`, `times`, `glob` and `index`. Editable code that defines such a name is `SYMBOL_OVERRIDE`, and calling such a name is `DANGEROUS_IMPORT` unless it is on the allowlist, also when the harness and the test driver define it. Either way integrity is `FAIL` and the run ends `STATIC_ANALYSIS_WARNING`, exit 11. A name that no protected header declares can be renamed or made `static` in the editable file. A name that a protected header declares cannot be made `static` (clang rejects a `static` definition after the header's external declaration), so the name has to be renamed in the protected header, the harness and the test driver, and the spec approved again (`leanc spec approve`); the message says so, and a repair loop that may only edit editable files cannot fix it. Calling a library function that a protected header only prototypes (for example `strncasecmp`) is `DANGEROUS_IMPORT` unless it is on the allowlist; without changing protected files, the only fix is to call an allowed function. Calling it through a protected header macro or `static inline` helper also works, but that changes a protected header and needs a new approval. A reserved-name hook that a protected header declares and the harness and the test driver define (for example `void __flog_trace(int);`) is `DANGEROUS_IMPORT` when editable code calls it; on main it passed (measured: `VERIFIED_BOUNDED` on main, `STATIC_ANALYSIS_WARNING` now). A target with a library name is `SYMBOL_OVERRIDE`, and the fix again renames the target in the spec, the protected header, the harness and the test driver and needs a new approval.
- Stricter than before: an import that only a protected header declares (project API), or a reserved name that a protected header's own macro or `static inline` helper calls and that is a library name for no other reason (wherever it is declared, if at all), must be defined by another editable file or by every native driver (`tests.driver`, `lean.vectors.driver`); otherwise it is `DANGEROUS_IMPORT`, because the native program would take the name from a system library the project never named. Measured: a protected header macro `#define FLOG_NOTE(m) ((void)__libc_system(m))` used by editable code ran its shell command in the sanitizer gate and ended `UNKNOWN` (exit 20) before; it now fails integrity with `DANGEROUS_IMPORT` and the sanitizer gate does not run; the result is the same with the prototype of `__libc_system` moved from the header into editable code. A header-declared `xdr_int` (a name the sanitizer runtime defines as a weak interceptor and no list knows) that editable code calls and nobody in the project defines passed integrity before and is now `DANGEROUS_IMPORT`; libc's `capset` and `ruserpass`, prototyped by a protected header and called by editable code, are now library names (`DANGEROUS_IMPORT`, exit 11, instead of `UNKNOWN`, exit 20). A hook that the harness and the test driver define (for example a reserved `__proj_trace` called through a header macro) still passes. A spec without a native driver is not affected. The rule looks at every driver the spec names, also when `gates` leaves out the gate that builds it: a spec with `gates: [compile, static_analysis, cbmc]` whose harness defines a header-declared name that editable code calls and whose test driver does not was `VERIFIED_BOUNDED` and is now `DANGEROUS_IMPORT`, and the same holds for a reserved name that only protected-header code calls; the fix is to define the name in the driver too or to drop the `tests` block, and both need a new approval. Cost: a spec that links an external library with `-l` and whose protected header re-declares that library's functions itself (instead of including the library's header), with editable code calling them directly, now fails; with the library's own header that call was already `DANGEROUS_IMPORT`.
- A library object that a protected header macro names (`#define F optarg`) stays admitted: it is the approved header's own use of a library object. A non-library, non-reserved name (function or object) that editable code reaches only through a protected header's own macro or `static inline` code also stays admitted without a native definition (it is not project API in the sense above); only a reserved name reached that way needs the driver's definition. A name that a protected header both declares and calls from its macro is in this second group.
- The sanitizer-instrumented test binary itself defines non-reserved names that no list knows (the sanitizer runtime's weak interceptors such as `cfree` and 30 `xdr_*` names, runtime internals, and crt and linker symbols such as `_end`, `_init`, `data_start`); a list of library exports cannot cover them, which is why the native-driver rule above asks for definition evidence instead. That evidence is the driver's object file, not the link: a weak driver definition of a name that the sanitizer runtime also defines weakly (`xdr_int`) loses to the runtime at link time, and a name that the linker itself assigns (`_end`) is never the driver's even when the driver defines it; both count as defined (measured: integrity passes, and a test that reaches the name crashes or fails).
- A protected header's macro or `static inline` helper that calls a function or reads a library object lets editable code use it through that macro or helper. An object name in a header macro body is admitted without any call evidence (for example `#define NOCASE_FIELD optarg`), also when it is passed through a header macro to an editable macro, unless editable text itself declares that name.
- A header-internal object-like alias (`#define CMP strcasecmp` then `CMP(...)`), or a line break or comment between a function name and its `(` in the header, does not count as a header call. Editable code that uses such a macro is rejected with `DANGEROUS_IMPORT`.
- A library object reached through a system macro does not count as header code (glibc's `#define stdin stdin` makes `stdin` come from a system macro). `stderr` and `stdout` are on the import allowlist, so a protected-header macro such as `#define NOCASE_LOG(m) fprintf(stderr, "%s\n", (m))` used by editable code passes. `stdin` is not: a protected-header macro or a protected `static inline` helper that reads `stdin` makes editable code that uses it fail integrity with `DANGEROUS_IMPORT` `'stdin'`, although integrity passes it on main. This is a known false failure.
- A clang JSON AST larger than 512 MiB is `ERROR` (`TOOL_ERROR`, exit 30). Its size grows quadratically with expression nesting depth because clang indents every level: a single expression of more than about a thousand chained operators exceeds the cap. Split such expressions.
- integrity makes three clang runs per editable unit, four for the harness, two for the test driver and one probe when a protected header declares a function or object: ten for a project with one editable file. When the spec has a native driver and a protected header declares a project or reserved name other than the target, or protected-header code calls a reserved name that is no library name, it adds one clang compile and one `nm` run per distinct native driver (two for a project with a test driver only, four with a separate Lean vector driver). A harness or unit that includes a large system header (`<immintrin.h>` gives a 165 MB AST) takes seconds instead of a fraction of a second.
- A configured harness or test driver that does not preprocess makes integrity `ERROR`, even in runs whose gates do not use it. A native driver (`tests.driver`, `lean.vectors.driver`) that does not compile with the sanitizer build's options also makes integrity `ERROR` (exit 30) when the native-driver rule needs its definitions, even in runs whose gates do not build it; before, such a driver failed only the sanitizer or Lean build.
- The CBMC check for editable definitions of harness definitions covers the verify units only (the vacuity units are the same editable code). It skips pairs defined at the same file and line, such as the same protected-header text.
- CBMC 5.95.1 decodes some narrow literals unlike clang, and no rule rejects them: an octal escape followed by a decimal digit (`"\08"`, `"\1234"`), `\e` / `\E`, and a char constant above 0x7f (`'\xff'`) under `-funsigned-char`.
- WP (Frama-C) reads its own libc in place of the system headers clang compiles, and the WP entered-file comparison checks only files in the snapshot. A protected header can therefore still make clang and Frama-C see different text without entering a different project file: `__has_include` of a header that only one of the two libcs has (glibc has `execinfo.h`, Frama-C's libc does not). The Frama-C preprocessing command was measured with Frama-C 33.0 only; a version that does not replace `%args` makes gcc fail on the literal argument (`ERROR`).
- The frame-size check measures each function at `-O0`. Inlining at a higher `-O` can merge frames, and the depth of a call chain is not checked. A protected header that picks a function body by `__OPTIMIZE__` is measured in its `-O0` form (editable code cannot name `__OPTIMIZE__`). A protected header that marks itself as a system header (`#pragma GCC system_header`, or a linemarker with flag 3) hides its own VLA warnings, as before, and a diagnostic pragma in a protected header can switch VLA warnings off for the rest of the file; the frame check then sees only VLAs in functions emitted at `-O0`.
- `PROVED` holds only relative to the approved ACSL contract, under WP's memory and machine model.
- The repair policy is defense in depth (textual rules). The real defense is the protected harness plus independent verifiers.
- C++20 has no formal gate (CBMC cannot parse modern C++, and ESBMC is not integrated), so the best C++ result is `UNKNOWN`.
- Lean proves a model, linked to the C code only through differential test vectors.
- bubblewrap is not a VM. Run high-risk workloads inside a separate container or VM.

Further documentation (Traditional Chinese): [architecture](docs/architecture.md) · [spec format](docs/spec-format.md) · [status semantics](docs/status-semantics.md) · [trust model](docs/trust-model.md) · [security](docs/security.md) · [experiments](docs/experiments.md) · [roadmap](docs/roadmap.md)
