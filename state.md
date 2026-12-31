# State of the maintenance work (written 2026-12-31 01:20Z; re-read everything on GitHub, do not trust this file)

main: 569fa8c. A pull request is merged only on the owner's own word that names it. There is no standing merge authority. The word given on 2026-12-24 covered #26 to #30 and is used up.

## Open pull requests, one stack, all with base main, in this order
| PR | branch | head | local branch | gate | corpus | waits for |
|---|---|---|---|---|---|---|
| #31 CBMC's model against the real program | claude/great-gauss-l0scdq-models | cd5c294 | camp-pr/X | pass, 14374 tests | 484 | owner's word |
| #32 141 more ways to succeed with a wrong program closed | claude/great-gauss-l0scdq-closer | 23a4bc6 | camp-pr/K2 | pass, 16141 tests | 707 | #31, owner's word |
| #33 second SAT solver (CaDiCaL) | claude/great-gauss-l0scdq-solver | 50b0086 | camp-pr/S2 | pass, 16250 tests | 707 | #32, owner's word |
| #34 fewer refusals of correct C | claude/great-gauss-l0scdq-accept | 0e33a27 | camp-pr/Y3 | pass, 16808 tests | 764 | #33, owner's word |

All gates ran against main 569fa8c. After #31 is merged: merge main into camp-pr/K2, push, rerun the gate, then #32 if its merge is authorised too; the same for #33 and #34.

## Campaign (many subagents, efficiency and accuracy of the whole system)
- Everything since #34 is joined in one local branch, camp/J5-final (snapshot of all campaign branches: claude/great-gauss-l0scdq-campaign-wip, its commit message lists names and heads). It becomes the fifth and last pull request of the stack; then open no further one until some are merged. The longer history of the packages X16, C, F and G is in older commits of this notes branch (state.md before 2026-12-31).
- d9a1cf8 (2026-12-30): full suite 20,832 tests, 0 failed, 0 skipped; full corpus 1,259 projects, 0 differences; 0 constraint violations.
- One independent look at the last ten commits (run wf_dbd569d1-f18) found one false success that these commits had brought (a struct whose name an enum or an empty struct also has: half of a link cleared) and one of the same cause that main has too. Both are being repaired on camp/J5-final after d9a1cf8 (commits 36db7e2 and later); a second agent checks the repairs.
- Weekly literature sweep of 2026-12-31 led to two faults of CBMC 5.95.1 that no rule knows (issues 9888 and 9889 of its tracker: a list without inner braces for an array of more than 1000 elements, the length of a variable array that uses a variable of the same declaration). Four agents look for neighbours (run wf_c296db6f-fe1, scratch int/lit5, script campaign/wf/hunt-reported-faults.js). Their findings are repaired on camp/J5-final after the look is settled.
- Comparison of 498 new corpus projects (int/newold/log.jsonl): 282 wrong programs end in success 234 times on main 569fa8c, 192 times on #34 0e33a27, 3 times on camp/J5-final (gaps/ja8, rj7, xj1); 216 others 136, 128 and 209 times. Main accepts three correct programs that the branch refuses: ctl/jn3x, lk16x, ja6x.
- Next: repair, then full suite (int/suiteq.py), full corpus (int/corpusq.sh), 221 ordinary programs (int/ordinary-final, alone on the machine), merge gate (int/gatepr.sh), fifth pull request on a new branch claude/great-gauss-l0scdq-<name>. Its text: campaign/pr/J5-draft.md, J5-decisions.md, J5-open.md (the lists of refused code were tried program by program, int/own/claims).
- After it: a docs-only change that shortens CLAUDE.md (170 KB on main, 388 KB on the branch) and the READMEs without losing a rule, prepared but not opened while the stack is full; Y5 (corpus pins name the rule that refuses: camp/Y5 271324e, old base) to be ported on top.
- Decided against: --refine-arrays (false alarms), --no-sat-preprocessor as a default, one pointer probe per variable.
- Refusals that the open pull requests added (main verifies these); name them when asking for the merge: lists, trees and maps whose records hold text end UNKNOWN from #32 on (camp/J5-final accepts most of them again); a harness expression with a printing call beside a read of the same array ends UNKNOWN from #31 on.
- Scratchpad: campaign/pr (texts of the pull requests, *-live.md), campaign/wf (workflow scripts), int (worktrees, helper scripts, results).

## Pin changes that need the owner
#31: m/arena, p/e_end_strong, p/e_end_untested, atk2/n19_bit_field_accented_name_in_typeof. #34: m/u_direct_call, m/u5_errno_isdigit; compared with #33 also atk2/r12_strtol_no_digits, atk2/r8_printf_string.

## Corpus sizes
424 on main 569fa8c, 484 on #31, 707 on #32 and #33, 764 on #34, 1,259 on camp/J5-final d9a1cf8.
