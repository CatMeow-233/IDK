from __future__ import annotations

from leanc.specs.model import Spec

WP_NOTE = """\
## Frama-C/WP proof obligations (this spec uses the `wp` gate)
The approved ACSL contract of `{target}` is in the protected header(s) {headers}; WP proves the editable code \
against it for ALL inputs, with runtime-error guards (-wp-rte) and smoke tests.{termination}
- {task}
- Allowed ACSL in editable code: inside function bodies `/*@ loop invariant ...; loop assigns ...; loop variant \
...; */` (directly before the loop), `/*@ assert ...; */`, `/*@ check ...; */`; contracts on NON-target `static` \
helper functions, written directly before the helper's definition; non-recursive `predicate` / `logic` \
definitions and `lemma`s. All of these are proved by WP, never assumed.
- Forbidden (the answer is refused): any ACSL contract on `{target}` itself (Frama-C would merge it with the \
approved one), `admit`, `axiom` / `axiomatic`, `inductive`, recursive logic definitions, `ghost` code, statement \
contracts, `\\false` in `requires`, macros inside annotations, `#define` of identifiers used by the approved \
contract.
- Code that WP misreads is refused even when every goal is proved: a union member access, a used bit-field, \
an enum or a struct or union with a tag that is defined inside a function (define it above the functions), a \
conversion between pointers to different types (`void *` included, so no `memset` or `memcpy` on anything but \
`char`) or one that drops `volatile`, a pointer to a struct member that is stored in memory, returned, indexed, moved \
or given to a library function, the address of an element of a member array at an index that is not a plain number \
(`s = &p->a[i]`, `set(&p->a[i])`: write `p->a[i].key = k` itself), and two parts of one expression of which one may \
change what the other uses (put a call or a `++` that changes memory in a statement of its own).
- Also refused: `x = c ? a : b` when `a` and `b` have different types (give both one type), a floating-point value \
converted to a typedef or enum type (write `(int)d`), a floating-point sum, difference, product or quotient converted to an \
integer in the same expression (store it in a variable first), a `float` compared with or converted to `double` (write `0.5f`), a \
64-bit integer converted to `float`, a list that initializes an array or structure of which an earlier designator set a part, \
`memset` with a value outside 0 to 127, a division, an arithmetic operation, a shift or a read behind a `++` whose value is \
not used (also as the condition of an `if` whose branch does nothing), and a `loop assigns` in or behind a `for behavior:` \
part (write one, first).
- Loop invariants must cover every variable the loop modifies (state its bounds and the property accumulated so \
far) and be followed by `loop assigns` listing exactly those variables; at loop exit the invariants plus the \
negated loop condition must imply the post-condition.
"""

REPAIR_TASK = (
    'An UNPROVED goal (FailureReport kind "unproved") is not a counterexample: if the code is right, add PROOF '
    "ANNOTATIONS in the editable sources; if it is wrong, fix the code."
)
GENERATION_TASK = (
    "Write the PROOF ANNOTATIONS together with the code: WP needs `loop invariant` and `loop assigns` on every loop, "
    "and a contract on every `static` helper the code calls."
)
TERMINATION_REQUIREMENT = " Termination is required: every loop needs a `loop variant` (and recursion a `decreases`)."


def wp_note(spec: Spec, *, generation: bool) -> str | None:
    if "wp" not in spec.gates or spec.wp is None:
        return None
    termination = TERMINATION_REQUIREMENT if spec.wp.require_termination else ""
    return WP_NOTE.format(
        task=GENERATION_TASK if generation else REPAIR_TASK,
        target=spec.target.function,
        headers=", ".join(f"`{h}`" for h in spec.sources.headers) or "(none)",
        termination=termination,
    )
