---
paths:
  - "leanc/pipeline/doctor.py"
  - "leanc/toolchain/*.py"
  - "tests/clang_driver_support.py"
  - "tests/cprover_support.py"
  - "tests/fixtures/release_defects/defects.json"
  - "tests/test_cross_platform.py"
  - "tests/test_doctor_*.py"
  - "tests/test_measured_releases.py"
  - "tests/test_release_defects.py"
  - "tests/test_toolchain_*.py"
---
# version probes, measured releases, defects of the pinned CBMC
- see .claude/rules/cbmc-runs-and-solvers.md: `second SAT solver`, `run ahead`
- see .claude/rules/approval-and-snapshot.md: `approved view`, `snapshot mtimes`
- see .claude/rules/wp-corrections.md: `wp corrections`
- see .claude/rules/lean.md: `lean second kernel`

- cprover version probes (same tool_version rule): cbmc, goto-cc (find_goto_cc, LEANC_GOTO_CC), goto-instrument (find_goto_instrument, LEANC_GOTO_INSTRUMENT), once in toolchain.environment.toolchain(); the inductive gate and leanc doctor read the pin only via toolchain.cprover.cprover_pin(ctx.tools / toolchain()): exactly one (cbmc-X.Y.Z) token per version line, each in TESTED_INDUCTIVE_CBMC, all equal, goto-cc line starts "gcc (goto-cc " (goto-ld/goto-as personalities also print the token); anything else -> inductive gate ERROR, never PASS.
- measured releases of the other formal gates: toolchain.cprover TESTED_BOUNDED_CBMC (cbmc gate: warning diagnostic unmeasured-cbmc-release + assumption line) and toolchain.framac TESTED_FRAMAC (wp gate: assumption line on PASS), both in the doctor rows (the Frama-C row fails where the wp gate ends ERROR: below MIN_FRAMAC_MAJOR, no why3, or corrections.compiler_argv fails; not required); no status effect, refusing another release = owner decision. add a release only after the tool-backed tests pass on it.
- llvm-dwarfdump version probe (same tool_version rule): toolchain.dwarfdump.find_llvm_dwarfdump (LEANC_LLVM_DWARFDUMP; else next to realpath(clang), /usr/lib/llvm-<major>/bin, /usr/bin/llvm-dwarfdump-<major>, llvm-dwarfdump-<major> on PATH, llvm-dwarfdump on PATH; first with clang's LLVM major, else the first found), once in toolchain.environment.toolchain(); the cbmc gate and leanc doctor accept it only via toolchain.dwarfdump.dwarfdump_problem (LLVM major == clang major); missing or other major -> cbmc gate ERROR, never PASS.
- toolchain.cxx.find_clangxx: return clang++ path unresolved (realpath of /usr/bin/clang++ is clang).
- cadical version probe (same tool_version rule): toolchain.cadical.find_cadical (LEANC_CADICAL alone if set, else bin/cadical beside lean, then PATH), real path, once in toolchain.environment.toolchain(); used only if its version line is in MEASURED_CADICAL and its path matches /[A-Za-z0-9_./+@,-]+: cbmc starts it through popen (sh -c) and quotes neither ; nor tab ( ) ` newline (measured: a solver path or TMPDIR with `;echo<TAB>s<TAB>UNSATISFIABLE;` makes a wrong program VERIFICATION SUCCESSFUL). none or another release -> every run as without it, never ERROR (doctor says why, and lets cbmc ask the solver once with the mounts of the gate: a wrapper script passes --version and does not start in the sandbox). read-only mounts of the second run only: its directory and ../lib (libc++ of the Lean build).
- defects of the pinned CBMC release: tests/fixtures/release_defects/defects.json (one small program each: native failure, VERIFICATION SUCCESSFUL on 5.95.1), found by running the regression tests of cbmc-5.95.1..develop (2026-12-23) on 5.95.1. to judge a newer release run tests/test_release_defects.py with it: a failing test_the_release_has_the_defect = fixed there. a defect whose answer is null has no step in Lean C (the cbmc gate passes exactly these: a test): the new release MUST have fixed it, or it stays a documented gap. an answer may be dropped only when every tested release has fixed the defect. a new defect goes into the list in our own words (upstream tests have a 4-clause BSD licence).
