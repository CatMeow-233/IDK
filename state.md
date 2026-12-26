# State of the maintenance work (written 2026-12-26 18:20Z; re-read everything on GitHub, do not trust this file)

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
- X16, documented gaps closed (state 2026-12-26 15:30Z): camp/X16-joined f22af34 (copied pointers, exact stores, _Bool bytes, const objects, assembly statements; checked) and camp/X16-helpers e576392 (library calls and element accesses that leave a member array, followed through helper functions; holds camp/X16-members; checked). In work: camp/X16-all (joined + helpers + camp/X18-linked-install 4852201 on camp-pr/Y3 0e33a27) and camp/X16-escapes (strcat and strncat through a pointer kept in memory succeed there while main refutes them: must be closed before the pull request; corpus gaps/s4, gaps/s5). Then: merge escapes into all, last look, full suite, gate, corpus, pull request on a new branch claude/great-gauss-l0scdq-<name>. With it the stack is 5 deep: open no further one.
- C, cheaper CBMC runs. The study of the 9 of 221 ordinary programs that end on time or memory limits is done (int/cost/report.json, prototype-loop-bounds.patch in the scratchpad). Main cause: every loop and recursion is unrolled to the one approved bound. In work since 2026-12-26 18:15Z (workflow run wf_5ff841a2-174, start 9e5d2b8 = camp/X16-all at that time): camp/C-bounds (smaller bounds found by the gate, proved by the unwinding assertions of the real run; --slice-formula in the vacuity run only; better remedies), then camp/C-waits (schedule of the second solver) on top of it, and camp/C-heap (heap blocks of constant sizes, study first). Decided against: --refine-arrays (CBMC then reports a violation two other settings refute), --no-sat-preprocessor as a default (slower on four programs), one pointer probe per variable (small gain, highest risk). Its pull request waits until the stack is shorter.
- Y5 (corpus pins name the rule that refuses): camp/Y5 271324e, based on an old tree; to be ported on top of X16 when the stack is shorter.
- Snapshot of all campaign branches: claude/great-gauss-l0scdq-campaign-wip (the commit message lists names and heads).
- Scratchpad: campaign/pr (texts of the pull requests, *-live.md), campaign/wf (workflow scripts), int (worktrees and helper scripts).

## Pin changes that need the owner
#31: m/arena, p/e_end_strong, p/e_end_untested, atk2/n19_bit_field_accented_name_in_typeof. #34: m/u_direct_call, m/u5_errno_isdigit; compared with #33 also atk2/r12_strtol_no_digits, atk2/r8_printf_string.

## Corpus sizes
424 on main 569fa8c, 484 on #31, 707 on #32 and #33, 764 on #34.
