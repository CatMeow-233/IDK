# State of the maintenance work (written 2026-12-27 20:30Z; re-read everything on GitHub, do not trust this file)

main: 569fa8c. A pull request is merged only on the owner's own word that names it. There is no standing merge authority. The word given on 2026-12-24 covered #26 to #30 and is used up.

## Open pull requests, one stack, all with base main, in this order
| PR | branch | head | local branch | gate | corpus | waits for |
|---|---|---|---|---|---|---|
| #31 CBMC's model against the real program | claude/great-gauss-l0scdq-models | cd5c294 | camp-pr/X | pass, 14374 tests | 484 | owner's word |
| #32 141 more ways to succeed with a wrong program closed | claude/great-gauss-l0scdq-closer | 23a4bc6 | camp-pr/K2 | pass, 16141 tests | 707 | #31, owner's word |
| #33 second SAT solver (CaDiCaL) | claude/great-gauss-l0scdq-solver | 50b0086 | camp-pr/S2 | pass, 16250 tests | 707 | #32, owner's word |
| #34 fewer refusals of correct C | claude/great-gauss-l0scdq-accept | 0e33a27 | camp-pr/Y3 | pass, 16808 tests | 764 | #33, owner's word |

All gates ran against main 569fa8c. After #31 is merged: merge main into camp-pr/K2, push, rerun the gate, then #32 if its merge is authorised too; the same for #33 and #34.

## Campaign in progress (many subagents, efficiency and accuracy of the whole system)
- X16, documented gaps closed: camp/X16-all ea673d8 (joined + helpers + linked install on camp-pr/Y3 0e33a27; checked by a second agent, both findings fixed; 134 + 52 corpus projects without a difference; full suite, corpus and gate not run). camp/X16-escapes c6452a0 (library calls through a pointer kept in memory), finished: the check found four ways in which a wrong strcat still succeeded while main refutes it (compound literal at file scope, store inside an assumption, read back as another pointer type, array named through offsetof, a row or a struct member); all ten findings fixed; 122 corpus projects without a difference; full suite, corpus and gate not run.
- camp/X16-base 9533eb4, finished: X16-all ea673d8, X16-escapes c6452a0 and C-heap a116da4 joined; the check found one false success (listed blocks of 72 bytes or more that hold pointers), fixed. Second join finished 2026-12-28 01:50Z: camp/X16-unions c4b9043 = 9533eb4 + camp/C-unions + 21 commits (the check found wrong programs that pass when a member array is written with __typeof__ or a pointer typedef; closed for all rules at once, corpus xt1-xt4). Known red test there: tests/test_inductive_attack_pipeline.py const_initialiser.c (still ERROR, wrong message first). Third join running: camp/X16-final = c4b9043 + camp/C-waits a0cb718 (campaign/wf/join-cheaper-runs.js, run wf_baa1d23d-174, started 2026-12-28 02:00Z).
- Search for further faults of CBMC 5.95.1 itself: first round finished 2026-12-27 20:00Z (four ways, each checked by a second agent; results int/X16/results/hunt.json, reproducers int/hunt). It had not run dry. False successes that main 569fa8c has too (three of them run again by the maintainer on main: a table without a length, a table of function pointers, an array nobody defines):
  - an array declared without a length and completed later in the same file: no bound check, stores lost; one that no checked file defines: a value from one path holds on all;
  - a call through a constant table that names one function: no check of NULL, index, division or overflow in the expression that names the function;
  - a pointer to a by-value parameter stays valid after the return; no dead-object check for a repeated access behind a block;
  - `u.word[i] ^= key` applied twice to later members of a union; pointer members of different types at one offset of a union (recursion);
  - variable-length arrays in the harness; a text in a static flexible array member; a constant float quotient one unit too low; fmod (main only);
  - a probe or an assumption reached through a value that CBMC invents (`warning: ignoring ...`).
  False counterexamples: negative pointer differences, ++ on int8_t at its limit, strcpy between two arrays of one struct, tagged unions through a pointer, two recursive calls in an arm of ?:, _Bool and enum bit-fields as floating values, flags bytes in a heap block of unknown size.
- F, closes these: workflow close-cbmc-faults (campaign/wf/make-fix-faults.py writes it), run wf_4424bd4e-157, started 2026-12-27 20:22Z from camp/X16-unions a038221. State 2026-12-28 02:00Z: F-calls d172006 finished; F-lengths and F-values repaired after their checks (running); F-unions building. Notes for the join: int/hunt/join-F-notes.md in the scratchpad. Branches camp/F-lengths then F-texts, camp/F-unions then F-paths (a standing comparison with real runs), camp/F-calls, camp/F-values. Then: join onto camp/X16-final, and a second search (invented reachability, library maths, memory functions with unknown length, struct parameters, contracts of the inductive gate, byte operators, linking).
- C, cheaper CBMC runs, from camp/X16-all at 9e5d2b8 (study: int/cost/report.json in the scratchpad; main cause: every loop and recursion is unrolled to the one approved bound).
  - camp/C-heap a116da4, finished: heap blocks by listed constant sizes in a run of their own that proves its list complete. n42_word_list, v42_no_sizeof, n40_load succeed now. It also closes false successes that main 569fa8c has too: bytes that realloc adds (atk2/hb7 hb8 hb9), calloc then realloc (hb2), a block size computed from an unknown number (hb1). Its fixes after the check (one blocking finding, realloc) were not looked at by another agent yet: put them into the last look.
  - camp/C-bounds 36a2011, finished: smaller loop bounds, proved by the unwinding assertions of the real run; its check's six findings (remedy texts, same-named static functions) are fixed. camp/C-waits a0cb718 (from 36a2011), finished: MiniSat and CaDiCaL take turns, the paused run keeps its work; five dear programs 557 -> about 400 CPU s.
  - camp/C-cleared 257e0f2 (from a116da4), finished: CBMC lost paths after two overlapping stores into a cleared block of unknown size (gaps/o8, now atk2/hb10; main accepts it), and set wrong bits for a store over a part of a bit-field in an object of unknown length. The check of camp/C-unions also looked at efd17e0 and 257e0f2: no finding.
  - camp/C-unions fb8431d (from 257e0f2), finished: CBMC read an element of an array of more than 64 elements in a union from a value that no store changes, so a wrong program succeeded and right ones were refuted (gaps/o9, now atk2/ua1; main 569fa8c accepts it, measured). Such an array gets a union of its own in the converted text, and both gates check CBMC's symbol tables for one that was missed. The check found two spellings (typeof, vectors) and hidden unions in harnesses that still passed; all fixed.
  - Decided against: --refine-arrays (false alarms), --no-sat-preprocessor as a default, one pointer probe per variable.
- Then: one join of X16-all, X16-escapes and the C branches (gate._verify needs one decision for the 5 s first try of C-heap and the search of C-bounds), last look, full suite, corpus, gate, one pull request on a new branch claude/great-gauss-l0scdq-<name>. With it the stack is 5 deep: open no further one.
- Y5 (corpus pins name the rule that refuses): camp/Y5 271324e, based on an old tree; to be ported on top of X16 when the stack is shorter.
- Snapshot of all campaign branches: claude/great-gauss-l0scdq-campaign-wip (the commit message lists names and heads).
- Scratchpad: campaign/pr (texts of the pull requests, *-live.md), campaign/wf (workflow scripts), int (worktrees and helper scripts).

## Pin changes that need the owner
#31: m/arena, p/e_end_strong, p/e_end_untested, atk2/n19_bit_field_accented_name_in_typeof. #34: m/u_direct_call, m/u5_errno_isdigit; compared with #33 also atk2/r12_strtol_no_digits, atk2/r8_printf_string.

## Corpus sizes
424 on main 569fa8c, 484 on #31, 707 on #32 and #33, 764 on #34.
