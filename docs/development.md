# Developing Lean C

[README](../README.md) · **English** · [简体中文](development.zh-Hans.md) · [繁體中文](development.zh-Hant.md)

This page is for people who change Lean C itself. It lists the rules of the source code, the packages, the checks to run after a change and before a merge, and the tools that the full test suite needs.

Contents:

- [Rules of the source code](#rules-of-the-source-code)
- [Packages](#packages)
- [Checks](#checks)
- [The examples](#the-examples)
- [The regression corpus](#the-regression-corpus)
- [The merge gate](#the-merge-gate)
- [Tools for the full test suite](#tools-for-the-full-test-suite)

## Rules of the source code

The rules are declared in [`constraints.toml`](../constraints.toml). It plays the role a yarn constraints file plays in a yarn project, and it is the single source of truth. `python -m scripts.constraints` checks those rules, and `tests/test_architecture.py` runs the same engine. Agent directives are in [`CLAUDE.md`](../CLAUDE.md) (what holds everywhere) and [`.claude/rules/`](../.claude/rules) (the rules of each group of modules); the layer block of `CLAUDE.md` is generated from `constraints.toml`.

- Strict one-way layering, an acyclic module graph, and top-level imports only:
  ```
  foundation < specs, lang, reports < rules, toolchain, llm < backends, repair < pipeline < cli < __main__
  ```
  Shared code moves down. A package `__init__` may re-export only its own submodules.
- No comments or docstrings in `leanc/`, `tests/` or `scripts/`, except in a `fixtures/` directory under `tests/` or `scripts/`. Express intent through names, constants, Enums and frozen dataclasses.
- No bare/`Exception`/`BaseException` handlers (the only exception is `except Exception` / `except BaseException` in `leanc/cli.py` `main()`, which exits 70; a bare `except:` is rejected there too) and no swallowed exceptions.
- Every `.py` file has at most 600 lines (same `fixtures/` exception).

## Packages

| Package | Role |
|---|---|
| `foundation` | statuses, models, reason codes, inductive scope texts, errors, hashing, redaction, workspace (path/symlink safety), sandbox, `run_command` (argv only, limits) |
| `specs` | spec schema, loading, hashing, approval and ledger |
| `lang` | C / C++ / Lean lexers, the loop-clause grammar |
| `rules` | pure trust rules shared by gates and repair policy (C, C++, ACSL, Lean, preprocessor, loop contracts and loop sites) |
| `toolchain` | tool discovery, the CPROVER release pin, `BackendContext` |
| `reports` | JSON / Markdown rendering |
| `llm` | provider interface, mock, OpenAI-compatible, prompts, response parsing |
| `backends` | gates: clang, analyzer, integrity, sanitizer, cbmc, inductive, counterexample, wp, lean |
| `repair` | patch application (fuzz 0), generation and repair policy |
| `pipeline` | verification controller, reason codes, generation, repair loop and its inductive guard, doctor, config, command bodies |
| `cli.py` | argparse + `main` only |

## Checks

Checks:

```bash
python -m scripts.constraints                       # all rules from constraints.toml; exit 1 on violations; --json
python -m scripts.constraints --fix                 # remove comments/docstrings only if the AST stays identical; regenerate the CLAUDE.md layer block
python scripts/affected_tests.py --run              # after a change: the tests the change vs HEAD can affect (import graph, fixture and example data; full suite when a path has no attribution), run with scripts.sharded_suite
python scripts/affected_tests.py --base main --run  # for a whole branch
python -m scripts.glibc_names                       # check leanc/rules/glibc_names.py against this host's glibc headers and shared libraries; --fix rewrites it
python -m scripts.sharded_suite                     # the full suite in several pytest processes (--jobs N, default the CPU count); test files as arguments restrict it
python -m scripts.merge_gate                        # before creating or merging a PR; runs the full suite and every example, so allow plenty of time
python -m scripts.corpus                            # regression corpus: every project in tests/fixtures/corpus vs pins.json; must print CORPUS PASS projects=<n> (exit 0)
python -m scripts.corpus --pin-changes-since main   # after a pins.json change: exit 0 only if every change is allowed without the owner
python -m scripts.refusal_faults leanc/rules/acsl.py --tests tests/test_acsl_rules.py  # switch off one refusal of a module at a time in a temporary copy; names the refusals no given test notices (exit 1)
```

## The examples

The script copies each example to a temporary project and approves it with a temporary `LEANC_HOME`. It then runs `verify` and `run --provider mock --regenerate` through the real CLI and compares the outcome with `expected.yaml`. `verify` and `run` of an example are independent and run in parallel, each with its own `LEANC_HOME` (`--jobs N`, default the CPU count); examples with the `wp` gate run last, one at a time, because a prover limit can count wall-clock time. SIGINT or SIGTERM stops the running children with their tools; no result is written. Output goes to `experiments/results/` (local, gitignored). Details: [docs/experiments.md](experiments.md).

## The regression corpus

`python -m scripts.corpus` copies every project under `tests/fixtures/corpus/projects/<set>/<project>` to a temporary directory, approves it with a fresh `LEANC_HOME` (`spec approve --yes`) and runs `verify --json`. The child, and the probe that checks where leanc is imported from, run as `python -P -s` (no user site directory) with every inherited `PYTHON*` variable removed, `PYTHONPATH` set to the repository only and `PYTHONDONTWRITEBYTECODE=1`, so neither files in a project nor the caller's `PYTHON*` variables or user site directory can replace leanc or a standard module in the child. The rest of the environment that starts `python -m scripts.corpus` is trusted: the Python settings of the runner process itself, `PATH` (it picks git and every tool leanc runs) and the local state of the repository.

Before anything runs, it refuses (exit 2, naming the project) a project that contains a `*.py` file, a top-level entry named `leanc`, a symlink, a special file or a file or directory name that does not round-trip through UTF-8 or is not printable, and a symlinked set directory, project directory or pins file. Each pins entry holds a `digest` (sha256 over the path, the owner-execute bit and the content of each regular file of the project; 64 lowercase hex characters) besides `class`, `exit_code`, `status` and `gates`; a project whose files no longer match its digest is reported and not run. It then compares the exit code, the status and every gate outcome with `tests/fixtures/corpus/pins.json`.

A digest mismatch, a timeout, a crash, unparsable or wrongly shaped output, a project without a pin and a pin without a project all count as differences. It prints one line per difference and then a summary. Exit codes: 0 and `CORPUS PASS projects=<n>` only for a full run without differences; 1 for differences (`CORPUS FAIL ...`, or `CORPUS PARTIAL ...` with differences); 2 for a usage or environment problem; 3 and `CORPUS PARTIAL differences=0 ...` for a `--only GLOB` run (repeatable; every pattern must match a project) without differences. Other options: `--jobs N` (default 2; projects with the `wp` gate run after the others, one at a time), `--json`, `--write-pins` (runs every selected project, records the digest and the observed result, keeps each entry's class; new entries are `pinned`; prints one `pin written: <key>: ...` line per changed entry, `digest <old> -> <new>` included; writes nothing and exits 1 if a project gave no result or an observed entry breaks the pins rules).

SIGINT or SIGTERM kills every running child with its descendants (a process whose parent has already exited is not found and keeps running), drops the projects not yet started, removes the work directories and exits 130 or 143 without a `CORPUS` line. pins.json is rejected (exit 2) if a key repeats at any level, a status is not a leanc status, an exit code is not the one leanc gives that status, a gate is not a `[gate, outcome]` pair of strings, a project key or a gate string is not printable, class `attack` appears outside the sets `atk`, `atk2` and `gaps`, a digest is missing, null or not 64 lowercase hex characters, or the file text is not exactly what `dump_pins` writes for it.

pins.json read at REV may use any formatting and may lack digests. Those sets have class `attack` (`gaps` holds reproducers of the known gate gaps); their controls `atk/i1x_included_ctrl`, `atk2/d1x_crc32_no_zlib`, `gaps/e8_ctl` and `gaps/e11_inc_harness`, and every other set, have class `pinned`. `--pin-changes-since REV` compares the work tree's `tests/fixtures/corpus/pins.json` with the same path at REV (git runs as `git --no-replace-objects -C <repository>` without any `GIT_*` variable); REV must be a commit, an ancestor of HEAD and not HEAD, else exit 2. If REV has no pins file it prints `needs owner decision: no pins file at REV: the corpus is new` and exits 1.

Allowed without the owner: an added project, and an `attack` entry going from a success status to COMPILE_ERROR, STATIC_ANALYSIS_WARNING, RUNTIME_TEST_FAILED, COUNTEREXAMPLE_FOUND, UNKNOWN or TOOL_ERROR with the same digest and class. Every other change (removal, class or digest change, any change of a `pinned` entry, other status moves) prints `needs owner decision` and exits 1.

## The merge gate

`python -m scripts.merge_gate` enforces fix → test → merge on the exact HEAD that will be merged. It runs these steps in order and stops at the first failure; there is no skip option:

1. Fetch the base with an explicit refspec. The checkout must be committed, HEAD must differ from the base, and HEAD must contain the base.
2. Check out the pinned HEAD into a fresh temporary worktree. Every later step runs there, with all `PYTEST_*`/`PYTHON*` variables stripped, and the gate verifies that `leanc` is imported from that worktree.
3. Run `python -m scripts.constraints`.
4. Run the full suite with `python -m scripts.sharded_suite`: groups of test files in parallel, then the tests that run Frama-C, with nothing beside them. The tests that ran must be exactly those that one plain `pytest --collect-only` lists, and the merged junit report must show more than 0 tests with no failures, errors or skips; a skip means a required tool is missing. A test process that crashes, is killed or writes no report fails the step.
5. Run `python -m scripts.run_experiments`, which must report N/N with N > 0.
6. Check approval compatibility: for every example directory unchanged since the base, an approval made with the base code must still be valid under the HEAD code. At least one example directory must be unchanged, otherwise the step fails.
7. Confirm the worktree is still at the pinned HEAD and clean.

SIGINT or SIGTERM stops the running step with its tools (with the same exception as in the corpus runner) and removes the worktree.

On success it prints `MERGE GATE PASS head=<sha> base=<sha>`. Right before merging, fetch and confirm that the remote base still equals that base sha (otherwise run the gate again), then merge only that head sha (`expectedHeadSha`, merge commit). Any new commit requires running the gate again.

## Tools for the full test suite

The full suite needs clang-18, gcc, CBMC 5.95.1 with its `goto-cc` and `goto-instrument` (the real-tool inductive tests run them; a missing goto tool or another release fails those tests, never skips them), bwrap, llvm-symbolizer under /usr/ and llvm-dwarfdump of clang's LLVM major version (both in package llvm-18) and an x86-64 CPU with AVX2 (SIMD tests execute AVX2 code). WP tests, and the integrity tests of `wp` specs, need Frama-C >= 33 with `-print-machdep-builtin-macros` (tested with 33.0), its `e-acsl-gcc` and `ocamlfind`, and with Alt-Ergo, Z3 and CVC5 (with Frama-C installed, a missing prover or `e-acsl-gcc` fails its tests, it does not skip them); tests of the second SAT solver need the `cadical` that ships with Lean; Lean tests need a Lean 4 toolchain with `leanchecker`, `leanexport` and `con-ron` (tested with 4.35.0; with Lean installed, a missing one fails its tests).

`tests/test_glibc_names.py` needs glibc 2.39 with its libc6-dev headers, the linux-libc-dev headers they include, `nm` and the shared libraries `libc.so.6`, `libm.so.6` and `libresolv.so.2` (the version `leanc/rules/glibc_names.py` is pinned to); it fails, never skips, on another glibc. When a tool is absent its tests are skipped, so the merge gate needs all of them.
