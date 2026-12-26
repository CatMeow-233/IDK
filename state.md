# State of the maintenance work (written 2026-12-26 11:10Z; re-read everything on GitHub, do not trust this file)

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
- X16, documented gaps closed: camp/X16-members ece43b6 (library calls that leave a member array), camp/X16-helpers e13fa59 on top of it (the same through parameters, results and element accesses; in check), camp/X16-stores 59d5308, camp/X16-pointers 6266618, camp/X16-small 69bc244; the last three are being joined in camp/X16-joined; plus camp/X18-linked-install 4852201 (Lean C in a linked directory). Next: join all with camp-pr/Y3, a last look by independent agents, gate, corpus, one pull request on top of #34 (then the stack is 5 deep: open no further one).
- Y5 (corpus pins name the rule that refuses): camp/Y5 271324e, based on an old tree; to be ported on top of X16 when the stack is shorter.
- Snapshot of all campaign branches: claude/great-gauss-l0scdq-campaign-wip (the commit message lists names and heads).
- Scratchpad: campaign/pr (texts of the pull requests, *-live.md), campaign/wf (workflow scripts), int (worktrees and helper scripts).

## Pin changes that need the owner
#31: m/arena, p/e_end_strong, p/e_end_untested, atk2/n19_bit_field_accented_name_in_typeof. #34: m/u_direct_call, m/u5_errno_isdigit; compared with #33 also atk2/r12_strtol_no_digits, atk2/r8_printf_string.

## Corpus sizes
424 on main 569fa8c, 484 on #31, 707 on #32 and #33, 764 on #34.
