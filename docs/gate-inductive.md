# The `inductive` gate

[README](../README.md) · **English** · [简体中文](gate-inductive.zh-Hans.md) · [繁體中文](gate-inductive.zh-Hant.md)

The opt-in `inductive` gate is for functions whose loops are too long to unroll. You write a contract for each loop, and CBMC proves by induction that the contract holds for any number of rounds. This page explains how to switch the gate on, what its harness and its contracts must look like, and what its verdict means. The fields of the spec are in the [spec format](spec-format.md) (Traditional Chinese).

These rules close ways in which a gate could pass code that was not really checked; the gaps that remain are listed under [Limitations](limitations.md). None of them can turn a failure into a success.

Each section was a row of one table, so the texts call the sections "rows"; a link shows which one is meant.

Contents:

- [Switching it on](#switching-it-on)
  - [Inductive profile (opt-in, C)](#inductive-profile-opt-in-c)
  - [`inductive` gate (opt-in)](#inductive-gate-opt-in)
- [Harness and contracts](#harness-and-contracts)
  - [Inductive harness](#inductive-harness)
  - [Inductive build](#inductive-build)
  - [What a contracted loop changes](#what-a-contracted-loop-changes)
- [The verdict](#the-verdict)
  - [Inductive verdict](#inductive-verdict)

## Switching it on

### Inductive profile (opt-in, C)

**Install**: nothing beyond `cbmc`: Ubuntu 24.04's package is CBMC 5.95.1, the only tested release, and ships `goto-cc` and `goto-instrument`

**Spec**: protected `inductive.harness`, editable `inductive.contracts`, `inductive.functions` (including `target.function`), gate `inductive` next to `cbmc`

**Status effect**: `VERIFIED_INDUCTIVE` (exit 0) when `cbmc` passes too; never `PROVED`; an inconclusive proof is `UNKNOWN`, and repair may then change only the contracts file

### `inductive` gate (opt-in)

Runs after `cbmc` for a spec whose `gates` list `inductive`; the spec validator then requires the `inductive` section, the `cbmc` gate and `verification.malloc_may_fail: false`. Like `cbmc`, `wp` and `lean`, it runs only after integrity passes and after the protected files are checked against the approval again. It needs `cbmc`, `goto-cc` and `goto-instrument` (`LEANC_CBMC`, `LEANC_GOTO_CC`, `LEANC_GOTO_INSTRUMENT`) whose version lines each carry exactly one `(cbmc-X.Y.Z)` token, all of the same tested release (5.95.1 only), with `goto-cc` in its gcc personality (`gcc (goto-cc ...`); anything else is `ERROR`. Every tool run of the gate (preprocessing, goto-cc, goto-instrument, the two CBMC runs and the property list between them) has the limits `verification.timeout_s` × `--timeout-scale` and `verification.memory_mb`; a timeout is `TIMEOUT`, never a partial pass. The target function must be claimed, which can make the gate slow (`examples/inductive_sponge`: about 35 s of CPU time for the verify run and 11 s for the vacuity run)

## Harness and contracts

### Inductive harness

`inductive.harness` is protected. Its `main()` (defined once, in that file) assumes the state invariant with `LEANC_ASSUME` on an arbitrary state, calls the claimed functions directly, asserts after the calls and contains at least one `LEANC_REACH`. Lean C instruments its own copy, and each of the following is `ERROR`:

- a path that reaches a second claimed call from the harness after an earlier one (checked per path by an inserted assertion, so no claimed function starts from another one's post-state);
- a `LEANC_ASSUME` or `__VERIFIER_assume` after a claimed call (in the same function, and per path), or a claimed call inside an assumption;
- a string `__VERIFIER_assume` or `__CPROVER_assume` (an asm label or alias attribute that gives a function that name);
- a claimed function used other than in a direct call, or never called;
- a reference to `main` inside a function body;
- any function of the editable sources entered before the claimed function (an editable predicate in an assumption, a setup call, an argument of the claimed call: every editable function gets an inserted entry check);
- a `return` in `main()` other than one final top-level `return`, or a `goto` in `main()`;
- an `=`, compound assignment, `++` or `--` in `main()` after its last `LEANC_ASSUME` (or its start) up to the end of the first claimed call, except the `=` of a plain declaration `T x = ...;`;
- a use of `exit`, `abort`, `_Exit`, `quick_exit`, `longjmp`, `raise`, `err`, `errx`, `verr`, `verrx` or another name that ends or leaves a path, in the harness unit or its headers, even as a function pointer value;
- a declaration that gcc tags as having no type specifier, or text gcc cannot parse, anywhere in the harness unit or its headers (the gcc check of [the implicit-int row](gate-cbmc.md#implicit-int-declarations-shift-counts-cbmc));
- a condition that assigns (see [that row](gate-cbmc.md#harness-conditions-that-assign));
- a word of the CBMC-only word list (see [the inductive build row](#inductive-build)) in the harness unit or its headers;
- a `leanc_` name;
- a read of an editable object whose initialiser the inductive run keeps (const, or with const parts);
- an `#include` of an editable source;
- preprocessings with and without `-DLEANC_VACUITY_CHECK` that differ in more than the `LEANC_REACH` expansions.

Not detected: other harness code narrows the covered states too (declaration initialisers, writes before the last `LEANC_ASSUME`, writes after the first claimed call, branches around the assertions, helper functions; a call of a CBMC built-in is not listed as an assumption unless it is `__CPROVER_assume`, and `__CPROVER_allocated_memory(0, 4096)` makes CBMC accept a null dereference, measured on a single file), so the approver must review the whole harness

### Inductive build

The gate works only on the `cbmc --preprocess` output of each editable unit, of the harness (with and without `-DLEANC_VACUITY_CHECK`) and of its copy models, with `SOURCE_DATE_EPOCH` of the run, as in the bounded gate; a `PREPROCESSING ERROR` line on stderr, output that is not valid UTF-8 and output without a linemarker for the unit itself are `ERROR`. The clauses of `inductive.contracts` must pass a strict grammar (no calls, assignments, `++` / `--`, `?:`, comma, address-of, `sizeof`, quantifiers, or macro names defined in `sources.editable` or standard ones such as `NULL` and `INT_MAX`; see [docs/spec-format.md](spec-format.md)), and only their fully parenthesised rendering is inserted, at the one `for` / `while` loop spelled on the contract's line with a `{` body; each `goto` in that body also becomes `{ ; goto out; }`, which means the same in C and keeps goto-instrument 5.95.1 from failing a correct loop (`loop_step_unwinding`).

Any other site, or a clause that does not compile (for example a protected-header macro name, which is not expanded there), is `contract_rejected` (`INCONCLUSIVE`). `goto-cc --verbosity 2` compiles the trusted units first (the copy models, then the harness) and the editable units after them. Before the units are linked, Lean C reads the symbol table of each unit compiled alone: a function or object that a trusted unit (the copy models, the harness with the headers it includes) and an editable unit both define is `ERROR`, also when a definition is `static` and when both come from the same header line, because goto-cc keeps one definition per name without a message (rename the editable one, or keep the definition out of what both sides compile; a C99 `inline` function defined in a protected header that the harness and an editable source both include is refused this way, also when the editable source carries its `extern inline` declaration).

Each unit's table is checked first: a function or object defined at a location that names no file (only a line directive such as `#line 1 "<reference>"` puts one there) is `ERROR` unless it is one of the 28 objects CBMC 5.95.1 defines itself, and so is a parameter or local with a `__CPROVER_` name at such a location, because the checks that bind names to units and that reject declared `__CPROVER_` names read symbols by file. For the same reason the preprocessed text of every editable unit and of the harness is checked before anything is compiled: text under a line marker whose name is empty or starts with `<` or a backslash, and any `#` that does not start a line marker, `#pragma` or `#ident` line as the preprocessor writes them, is `ERROR` (CBMC 5.95.1 also takes a line marker after blanks, in the middle of a line and with a `line` word; a built-in declared again at such a location, for example `void __CPROVER_havoc_slice(void *, unsigned char);` after `#line 1 "<built-in-additions>"`, changes how CBMC converts the arguments of its calls and is seen by no symbol check).

A `#pragma CPROVER` line in that text is `ERROR` as well, wherever it comes from (the preprocessor writes a `_Pragma` operator as such a line): `#pragma CPROVER check push` followed by `#pragma CPROVER check disable "bounds"` in a protected header switches CBMC's bounds check off for the rest of every unit that includes it, and the pragma rule of the integrity gate reads editable code only. Before anything is compiled, the preprocessed text of every editable unit and of the harness (headers included, literals excluded) must hold no word that CBMC 5.95.1 reads as a keyword or drops without a message where gcc and clang read an ordinary name: the `__CPROVER_` keywords (`__CPROVER_thread_local`, `__CPROVER_bool`, ...), `__declspec`, `_declspec`, `__offsetof__`, a bare `offsetof`, `__cdecl`, `__cdecl__`, `_cdecl`, `__stdcall`, `_stdcall`, `__fastcall`, `_fastcall`, `__thiscall`, `__vectorcall`, `__clrcall`, `__w64`, `__aligned` / `__aligned__` other than as an attribute name, `restrict` in a gnu89/gnu90 spec, `asm` and `typeof` in the editable units of a spec whose build standard is not a gnu one (the compilers read names there, CBMC always reads keywords), and any other `__CPROVER_` name that is not called; such a word is `ERROR` (a `typedef` named `__CPROVER_thread_local` makes the declared input an `int` for CBMC, and a field named `__w64` is left out of its struct).

The type words whose size, alignment or precision CBMC 5.95.1 takes differently from gcc and clang are `ERROR` in the same texts: `__bf16` (IEEE half precision for CBMC), `_Float32x` (4 bytes instead of 8), `_Float64x` (8 instead of 16), `__float80`, `_Float128x`, `_Decimal32`, `_Decimal64`, `_Decimal128`, and `_Complex`, `__complex__`, `__complex` (alignment 1 for CBMC, so the layout of a struct holding one differs). This refuses honest projects too, by design: glibc declares `_Float32x` and `_Float64x` functions in `<stdlib.h>`, `<math.h>` and `<wchar.h>` under `_GNU_SOURCE`, `<immintrin.h>` uses `__bf16`, and `<complex.h>` and `<tgmath.h>` use `_Complex`; such a project gets no inductive verdict.

`long double` in the harness is `ERROR` too, by the row "[words the two front ends read differently](gate-integrity.md#words-the-two-front-ends-read-differently)". In the linked symbol table every trusted symbol must stay bound to its own definition, no `<trusted name>$link<N>` rename may exist (also between two statics: rename the editable one), no symbol of an editable file may be named `leanc_...` and no `__CPROVER_` name may be declared in a source file; otherwise `ERROR`. A goto-cc warning `function 'f' is not declared` is `undeclared_function` (`INCONCLUSIVE`). Then `goto-instrument --dfcc main --apply-loop-contracts` runs (never `--loop-contracts-file`, never without `--dfcc`); a loop outside the harness and the CBMC library that is still uncontracted is `loop_without_contract` (`INCONCLUSIVE`), and CBMC is not run. `memcpy`, `memmove` and `memset` are replaced by models that check the source and destination ranges (and, for `memcpy`, no overlap) and then make the destination contents arbitrary; non-const static objects start arbitrary; allocations never fail

### What a contracted loop changes

CBMC 5.95.1 proves a loop contract from a state in which every object that it sees changing is arbitrary. It misses some, so Lean C handles these cases itself. The last element of a range `__CPROVER_object_upto(p, n)` whose size is not a constant kept its old value: Lean C supplies the function that makes the range arbitrary, and that function checks its own result (`contract_rejected` if the check fails: name the array itself then, for example `m[row]`). The gate is `INCONCLUSIVE`, before any proof, when a function that a contracted loop calls, directly or not, keeps a static local variable that is not const (declare it at file scope and list it in `assigns`) or is named `nondet...`, `__VERIFIER...`, `_assert` or `_wassert`; when it calls a function of the harness that has a loop (`loop_without_contract`: CBMC does not compare what that loop writes with `assigns`; write the function without a loop; a `do { ... } while (0)`, also of a macro, counts as one only if it holds `break` or `continue`, in the editable code too); when a variable has a name that ends with `$object`; and when code writes through a pointer that may hold any address, for example one that an `assigns` entry covers (CBMC can then change no object at all), or reads through it more than once where the reads can give different values (CBMC can then give them one value); keep the pointer out of `assigns` and move an index, or let an iteration finish its reads before the pointer or the memory changes.

CBMC also loses the jump that stands directly in front of a loop (`if (c) { while (...) } else ...` lost its `else` branch), so Lean C puts each loop into a block of its own behind an assumption that always holds, and looks at the linked program afterwards. An inner loop that ends in its first turn was not compared with the `assigns` clause around it: Lean C now demands that the outer clause covers every entry of an inner one, also of a loop in a function that the outer loop calls. A bit-field in `assigns` is `contract_rejected` (name the struct: `*c`), and a loop that writes a bit-field which can reach into the next byte (8 bits from bit 4) must have the whole struct in `assigns`.

Editable code and clauses may not use a name that starts with `lean_c_`. A call with more arguments than the function declares (`...`) is `INCONCLUSIVE` if the function writes or calls anything: DFCC would lose its list of allowed writes. A contracted loop may neither allocate nor free memory; the message says so, and also names the way out for a `_Bool`, for a variable that changes on the way out of an inner loop and for a function that calls itself from a loop

## The verdict

### Inductive verdict

The verify run is `cbmc dfcc.goto --no-library <checks> --retain-trivial-checks --unwind U --unwinding-assertions --no-self-loops-to-assumptions [--object-bits N] --json-ui`, with U = max(`verification.unwind`, longest assigns list + 2) and only the mandatory check classes (`bounds`, `pointer`, `div-by-zero`, `signed-overflow`, `pointer-overflow`, `undefined-shift`): from an arbitrary state, legitimate modular arithmetic and leaks are meaningless, so the `verification.checks` and `contract.safety` classes keep only the bounded result. Every contract must map to exactly one CBMC loop with all five classes `loop_invariant_base`, `loop_invariant_step`, `loop_decreases`, `loop_assigns` and `loop_step_unwinding` (otherwise `ERROR`); a contract without any of them (its loop is not reached from the harness) is `contract_rejected`.

The vacuity run has no check flags and no `--no-self-loops-to-assumptions`, and decides only the probes: `--show-properties` lists the properties of the same program, and each probe among them is selected with `--property` (an unreadable list or a selected probe without a result is `ERROR`). It must reach every `LEANC_REACH` site, a `leanc_function:<f>` probe at the entry of each claimed function, a `leanc_loop:<file>:<line>` probe at the start of each contracted loop body (for an inner loop in the later turns of the loops around it, so `for (j = 0; j < i; j++)` is no problem) and a `leanc_return:<f>` probe right after each claimed call; an unreached probe is `vacuous_harness`.

A property that does not hold gives `INCONCLUSIVE` with a reason code: `inductive_step_failed`, `suspected_non_termination` (the decreases clause, at the loop), `unwind_insufficient`, `unmodelled_callee` or `property_unproved`. These failures have kind `unproved` and are never counterexamples, because each claimed call and each loop starts from an arbitrary state that real executions may never reach. An undecided property, a broken harness rule or harness assertions missing from CBMC's property list are `ERROR`. The gate ends `PASS`, `INCONCLUSIVE`, `TIMEOUT` or `ERROR`, never `FAIL`. Beside these runs CBMC checks the same linked program without the contracts, each loop cut at `verification.unwind`, for at most about 10 seconds: a check that fails there is a real execution, so it takes the success away; no answer changes nothing. A required `PASS` together with `cbmc` `PASS` gives `VERIFIED_INDUCTIVE`, and the scope it states is listed in `assumptions`
