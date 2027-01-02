# Lean C

**English** · [简体中文](README.zh-Hans.md) · [繁體中文](README.zh-Hant.md)

Spec-first, verifier-checked AI code generation for C17, with optional parts for C++20, Frama-C/WP and Lean 4. Research prototype.

An AI writes the code. Independent tools decide whether it is correct, and they check it against a spec that a human has approved and hash-locked. Those tools are Clang, the Clang Static Analyzer, ASan/UBSan/LSan, CBMC and, optionally, CBMC loop contracts (the opt-in inductive profile), Frama-C/WP and Lean 4.

```
requirement -> spec draft (untrusted) -> human approval (hash-locked, HMAC-signed)
  -> code generation -> compile -> integrity gate -> static analysis -> sanitizer tests
  -> CBMC -> (opt-in) inductive CBMC loop contracts -> (optional) Frama-C/WP -> (optional) Lean 4
  -> counterexample -> AI repair (policy-checked, max N rounds) -> re-verify -> JSON / Markdown report
```

Contents: [What a result means](#what-a-result-means) · [Install](#install) · [Quick start](#quick-start) · [Concepts](#concepts) · [Commands](#commands) · [Statuses and exit codes](#statuses-and-exit-codes) · [Gates](#gates) · [Configuration](#configuration) · [LLM providers](#llm-providers) · [Optional tools](#optional-tools) · [Examples](#examples) · [CI and AI agents](#ci-and-ai-agents) · [Developing Lean C](#developing-lean-c) · [Limitations](#limitations) · [More documentation](#more-documentation)

## What a result means

You say what a function must do and how it is checked. You read that text and approve it. From then on the AI can change the code but not the checks, and Lean C reports a success only when every check that you asked for has run and passed.

There are three kinds of success. From the strongest to the weakest:

| Result | What it says | What it does not say |
|---|---|---|
| `PROVED` | Frama-C/WP has proved the contract that you approved, for every input that the contract allows | that the contract asks for the right thing. The proof relies on Frama-C's model of C |
| `VERIFIED_INDUCTIVE` | everything that `VERIFIED_BOUNDED` says. In addition, CBMC has checked the functions that you name with loops of any length, against the assertions of a second check program (the inductive harness) | anything about inputs that the second program leaves out, or about properties that it does not assert |
| `VERIFIED_BOUNDED` | CBMC has searched every execution of your check program (the harness), in which every loop ends within a fixed number of rounds, and has found no error | anything about inputs that the harness leaves out, about properties that it does not assert, or about larger inputs and longer loops |

Lean C never reports a weaker result as a stronger one. Everything else is no success: if a tool runs out of time, crashes or is skipped, or if a check proves nothing because no input reaches it, the result is `UNKNOWN`, `TIMEOUT` or `TOOL_ERROR`. "No error found" alone is never reported as a success.

No tool can tell whether you wrote down the right requirement. That stays your job; the [limitations](#limitations) say what else is left open.

## Install

You need Linux or WSL2 (the commands below are for Ubuntu 24.04) and Python 3.11 or newer.

Run these commands in a copy of this repository:

```bash
sudo apt-get install -y clang-18 libclang-rt-18-dev llvm-18 cbmc gcc bubblewrap python3-venv
python3 -m venv .venv            # needed because Ubuntu's own Python refuses pip install
. .venv/bin/activate             # again in every new shell
pip install -e ".[dev]"          # runtime deps: pydantic, PyYAML; dev: pytest
leanc doctor                     # probes clang, analyzer, sanitizers, gcc, CBMC, goto-cc, goto-instrument, llvm-dwarfdump, CaDiCaL, bwrap sandbox + network isolation, LLM config
```

`leanc doctor` tries every tool and tells you how to repair what is missing. It exits with 30 when a required tool does not work. You need a working bubblewrap sandbox: without it the tests are not run, and the result is at most `UNKNOWN`.

The checks were measured with CBMC 5.95.1, which is the version in Ubuntu 24.04, and with Frama-C 33.0. Another CBMC release or a newer Frama-C also runs, and `leanc doctor` and the report then say that it was not measured; only the `inductive` gate insists on CBMC 5.95.1. More is under [`leanc doctor`](docs/commands.md#leanc-doctor).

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

`spec approve` shows what you are about to trust and asks you to type `approve`. The last `verify` prints one line for each check and ends like this:

```
  compile          PASS          compiled 1 file(s) ...
  integrity        PASS          source integrity OK: src/safe_array.c ...
  static_analysis  PASS          static analyzer: no findings in 1 file(s)
  sanitizer        PASS          3/3 test case(s) passed ...
  cbmc             PASS          CBMC: all 43 properties hold for the approved harness within unwind 9 ...
STATUS    VERIFIED_BOUNDED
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
| spec | the file `spec.yaml`: the function, its contract in words, the files, the checks and their limits |
| harness | a small C program that calls your function with arbitrary inputs and asserts what must hold |
| protected files | the spec, the harness, the tests and the headers. You approve them; the AI can never write them |
| editable files | the C files that the AI writes (`sources.editable`) |
| approval | `leanc spec approve` records the hash of every protected file and signs it. After any change to one of them the status is `SPEC_UNAPPROVED` until you raise `version` and approve again |
| gate | one check, such as `compile` or `cbmc`. Every gate that the spec lists must pass |
| run | one call of `verify`, `repair`, `run` or `generate`. Its report and all tool output are kept in `.leanc/runs/` |

The harness is the heart of a spec. This is the main part, shortened, of the one from the quick start (`demo/harness/safe_array_get_harness.c`):

```c
size_t len = nondet_size_t();          /* any value */
size_t idx = nondet_size_t();
LEANC_ASSUME(len <= MAX_LEN);          /* what the caller has to guarantee */

int rc = safe_array_get(arr, len, idx, out);
LEANC_REACH("after_call");             /* some input must get here, or the result does not count */

if (arr == NULL || out == NULL) {
    assert(rc == SAFE_ARRAY_ERR_NULL);
} else if (idx >= len) {
    assert(rc == SAFE_ARRAY_ERR_RANGE);
    assert(out_cell == out_before);    /* nothing was written */
} else {
    assert(rc == SAFE_ARRAY_OK);
    assert(out_cell == storage[idx]);
}
```

CBMC takes every value of the `nondet_*` inputs that the assumption allows, all at once, and looks for one that breaks an assertion or reads outside an array. So two things deserve your care when you review a harness: an `LEANC_ASSUME` that excludes too much, and an `assert` that asks too little.

To write your own spec:

1. Start from `leanc init`, or let a model write a draft with `leanc spec draft`. A draft is never trusted.
2. Describe the function and its files in `spec.yaml`. `demo/spec.yaml` from the quick start is a complete example in English; [all fields](docs/spec-format.md) are described in Traditional Chinese.
3. Write the harness and a test driver with a few cases.
4. Read everything again, also with `leanc spec review`, and approve it.
5. When the code passes, `leanc spec strength` tries small changes to a copy of it and shows you those that your checks do not notice. Such a change can still be harmless; you have to look at it.

Rule for any agent: never edit protected files, and never run `spec approve` on a human's behalf. Approval is the trust boundary.

## Commands

| Command | Purpose |
|---|---|
| `leanc doctor` | check the installed tools and the sandbox |
| `leanc init [DIR]` | create a project from a template |
| `leanc spec draft --id ID --requirement TEXT` | let a model write a draft of a spec into `drafts/` |
| `leanc spec review SPEC` | show what you would approve, and what changed since the last approval |
| `leanc spec approve SPEC --by NAME` | approve the spec and the protected files |
| `leanc spec status SPEC` | say whether the approval is still valid |
| `leanc spec strength SPEC` | show small changes to the code that your checks let pass |
| `leanc generate SPEC` | let the model write the code; nothing is verified yet |
| `leanc verify SPEC` | run every gate on the code as it is |
| `leanc repair SPEC` | verify, and let the model repair the code while a gate fails |
| `leanc run SPEC` | all of it: generate if needed, verify, repair, report |
| `leanc report [RUN]` | show the report of a run, by default of the latest one |

Options that you will need soon:

- `--json` prints one JSON object instead of text (for `report`: `--format json`).
- `--provider openai` uses a real model ([LLM providers](#llm-providers)).
- `--gates compile,cbmc` runs only some of the gates; the result is then at most `UNKNOWN`.
- `--timeout-scale 3` gives the tools three times as long.
- `--no-write` keeps the repaired code out of your files. After a repair, exit 0 then speaks of the repaired copy in `.leanc/runs/`, not of your files.

`leanc COMMAND --help` shows the options of a command. The complete list is in [Commands, statuses and settings](docs/commands.md).

## Statuses and exit codes

| exit | status | meaning |
|---|---|---|
| 0 | `PROVED` | the `wp` gate proved the approved contract, and every other gate passed |
| 0 | `VERIFIED_INDUCTIVE` | the `inductive` gate and every other gate passed |
| 0 | `VERIFIED_BOUNDED` | the `cbmc` gate and every other gate passed |
| 10 | `COMPILE_ERROR` | the code does not compile |
| 11 | `STATIC_ANALYSIS_WARNING` | the static analyzer found a problem, or the code breaks a rule of the `integrity` gate |
| 12 | `RUNTIME_TEST_FAILED` | a test failed, or a sanitizer reported an error while it ran |
| 13 | `COUNTEREXAMPLE_FOUND` | CBMC found an input that breaks the code, or a prover refuted a proof goal |
| 20 | `UNKNOWN` | no conclusion; the report names the reason, for example a loop bound that is too small |
| 21 | `TIMEOUT` | a tool ran out of time |
| 30 | `TOOL_ERROR` | a tool failed, or its answer cannot be used |
| 40 | `SPEC_UNAPPROVED` | the spec is not approved, or a protected file changed since |
| 50 | `REPAIR_EXHAUSTED` | the repair loop ended without a success and changed none of your files; code that `run` generated before it stays |
| 2 | — | wrong usage or wrong input |
| 70, 130 | — | internal error; interrupted with Ctrl-C |

`leanc generate` also exits with 0 when it has written the code, although nothing is verified yet. The exact meaning of every status is in [Statuses and exit codes](docs/commands.md#statuses-and-exit-codes).

## Gates

The gates run in this order. `integrity` follows every `compile` that passes, also when the spec does not list it. If it does not pass, the gates that run or prove the code do not start.

| Gate | What it checks | What it cannot tell | Details |
|---|---|---|---|
| `compile` | clang compiles the code with the options of the spec | what the code does | [spec format](docs/spec-format.md) (Traditional Chinese) |
| `integrity` | the code follows rules that keep the later checks honest: for example, it does not replace library functions, it calls only allowed ones, and it uses no C that the tools read in different ways | whether the code is right | [`integrity`](docs/gate-integrity.md) |
| `static_analysis` | the Clang Static Analyzer reports nothing | whether there are errors left; it misses many | [spec format](docs/spec-format.md) (Traditional Chinese) |
| `sanitizer` | your tests pass, and AddressSanitizer, UndefinedBehaviorSanitizer and LeakSanitizer report nothing | anything about paths that no test takes | [`sanitizer`](docs/gate-sanitizer.md) |
| `cbmc` | every execution of the harness, up to the loop bound: the assertions hold, and there is no access outside an array, no bad pointer, no division by zero and no signed overflow. If the spec also has the `sanitizer` gate, many inputs are then tried out on the compiled program | anything about inputs that the harness leaves out, about properties that it does not assert, or about longer loops | [`cbmc`](docs/gate-cbmc.md), [C that CBMC reads differently](docs/gate-cbmc-c-code.md) |
| `inductive` (opt-in) | the same for loops of any length. Every loop needs a contract; you write it, or the model does in a repair | anything about inputs that its harness leaves out, or about properties that it does not assert. It looks for fewer kinds of errors than `cbmc` | [`inductive`](docs/gate-inductive.md) |
| `wp` (optional) | Frama-C/WP proves the ACSL contract for every allowed input | whether the contract is what you want | [`wp`](docs/gate-wp.md) |
| `lean` (optional) | Lean 4 proves theorems about a model of the function, and test vectors compare the code with the model | whether the code and the model agree on all other inputs | [`lean`](docs/gate-lean.md) |

When a gate refuses code, its message usually names the file and the line and says what to write instead. The pages above explain the rules.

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
| `LEANC_HOME` | directory of the key that signs approvals (default `~/.config/leanc`). Keep it outside your project |
| `LEANC_JOBS` | how many tool runs may run at the same time |
| `LEANC_CLANG`, `LEANC_CBMC`, `LEANC_FRAMAC`, `LEANC_LEAN` | paths of tools that are not found by themselves |

All variables are in [Environment variables](docs/commands.md#environment-variables).

## LLM providers

`mock` is the default. It replays fixed answers from the `mock/` directory of a project, so it needs no network and says nothing about a real model.

`openai` talks to any endpoint with the OpenAI chat-completions interface:

```bash
export LEANC_API_KEY=... LEANC_MODEL=<model>
export LEANC_BASE_URL=http://localhost:8000/v1     # only for another endpoint than api.openai.com
leanc spec draft --id my-func --requirement "Implement ..." --provider openai
leanc run path/to/spec.yaml --provider openai
```

The API key never appears in logs or reports and is not passed to the tools. Timeouts, retries, token limits and the other variables are in [LLM providers](docs/commands.md#llm-providers).

## Optional tools

| Feature | Install | Spec | Status effect |
|---|---|---|---|
| Frama-C/WP | Frama-C 33 or newer with WP, from opam ([commands](docs/gate-wp.md#installing-it)) | a contract in ACSL in a protected header, and the gate `wp` | the only way to `PROVED` |
| Lean 4 | a release unpacked to `/opt/lean/<version>`, or elan | a protected model and theorems, and the gate `lean` | adds evidence about the model; never `PROVED` |
| C++20 | `clang++` (part of clang-18) | `language: {name: cpp, standard: c++20}` | no C++ model checker is available, so the best result is `UNKNOWN` |
| Inductive gate | nothing more: the `cbmc` package has what it needs | a second harness, a file with loop contracts, and the gate `inductive` | `VERIFIED_INDUCTIVE` |

`leanc doctor` reports whether each of them can be used.

## Examples

Every `examples/<name>/` contains `spec.yaml`, protected `include/`, shipped (usually buggy) `src/`, `mock/` fixtures and `expected.yaml`. Examples with a `cbmc` gate also have a protected `harness/` (the two C++ examples have none), and examples with a `sanitizer` gate have protected `tests/` (`vacuous_harness` has none). `inductive_sponge` also has the protected inductive harness `harness/sponge_inductive.c` and the editable contracts file `inductive/loops.json`.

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
| `inductive_sponge` | correct; the opt-in `inductive` gate claims `sponge_absorb` for every length up to 2^48 | `VERIFIED_INDUCTIVE` | `VERIFIED_INDUCTIVE` (no repair round) |

To run them all and compare the results with the table (the three `wp_` examples need Frama-C, and `lean_clamp` needs Lean 4):

```bash
python -m scripts.run_experiments                       # every example; expect N/N matches
python -m scripts.run_experiments --only array_oob div_by_zero
```

## CI and AI agents

Use `--json` and decide by the exit code. An agent that repairs code reads `verification.failures`, edits only the editable files and verifies again. It stops at exit 0, at 40 (a human has to approve), and at 20, 21 and 30 (usually no error in the code). The JSON fields, the files of a run and the rules for repairs are in [Machine interface](docs/machine-interface.md).

## Developing Lean C

The source code has strict rules: layers that import only downwards, no comments or docstrings, at most 600 lines per file. They are declared in [`constraints.toml`](constraints.toml).

```bash
python -m scripts.constraints             # check the rules
python scripts/affected_tests.py --run    # run the tests that your change can affect
python -m scripts.merge_gate              # before a merge: the full suite and every example
```

Packages, the regression corpus, the merge gate and the tools for the full suite are in [Developing Lean C](docs/development.md).

## Limitations

These matter most. The [full list](docs/limitations.md) has the others, and the page of a gate names the gaps of its own rules.

1. **The harness decides what is checked.** Inputs that it leaves out and properties that it does not assert are not covered. `leanc spec strength` shows you small changes to the code that your checks let pass, but that is no proof that nothing else gets through.
2. **`VERIFIED_BOUNDED` ends at the bound.** It says nothing about longer arrays or more loop rounds than the harness and `unwind` allow.
3. **A check can compare the code with itself.** When a harness or a test compares the result with a function that only the AI-written code defines, wrong code can pass. `leanc spec review` lists such names; look at them before you approve. It does not read the inductive harness, so read that one yourself.
4. **Tests cover only the paths they take, and the compiler is trusted.** The formal results are about the C source. A wrong translation by the compiler can stay unseen.
5. **Some undefined behaviour is not reported.** Misaligned accesses are seen only by UndefinedBehaviorSanitizer, on the inputs of your tests. Of the reads of uninitialised memory only the static analyzer finds some.
6. **`PROVED` relies on Frama-C's model of C.** Its own library headers define some constants and types differently from glibc. Code that depends on one of them can be `PROVED` and still be wrong.
7. **`VERIFIED_INDUCTIVE` speaks only of the inputs that its harness lets through and of what it asserts.** The report lists the harness's assumptions, but other code in the harness can leave inputs out too, so review all of it. Some accesses that leave an array but stay inside the same struct are not reported.
8. **Correct code is refused sometimes.** Examples are functions of your own with the name of a library function, `long double`, SIMD instructions, inline assembly, some compiler options, and headers that give two compilers different code. You then get `UNKNOWN`, `STATIC_ANALYSIS_WARNING` or `TOOL_ERROR`.
9. **The rules were measured with CBMC 5.95.1 and Frama-C 33.0.** Another version can read C in another way.
10. **C++ has no formal gate.** The best result for C++ code is `UNKNOWN`.
11. **Lean proves a model, not the C code.** Only test vectors connect the two.
12. **The sandbox is not a virtual machine.** Run code that you really distrust in a separate container or VM.

## More documentation

These pages exist in English, Simplified Chinese and Traditional Chinese: [commands, statuses and settings](docs/commands.md) · the gates [`integrity`](docs/gate-integrity.md), [`sanitizer`](docs/gate-sanitizer.md), [`cbmc`](docs/gate-cbmc.md) (and [C that CBMC reads differently](docs/gate-cbmc-c-code.md)), [`inductive`](docs/gate-inductive.md), [`wp`](docs/gate-wp.md), [`lean`](docs/gate-lean.md) · [machine interface](docs/machine-interface.md) · [limitations](docs/limitations.md) · [developing Lean C](docs/development.md)

Further documentation (Traditional Chinese): [architecture](docs/architecture.md) · [spec format](docs/spec-format.md) · [status semantics](docs/status-semantics.md) · [trust model](docs/trust-model.md) · [security](docs/security.md) · [experiments](docs/experiments.md) · [roadmap](docs/roadmap.md)
