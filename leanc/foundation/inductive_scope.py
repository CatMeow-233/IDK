from __future__ import annotations

__all__ = [
    "COVERED_EXECUTIONS",
    "HARNESS_NARROWING",
    "SUBOBJECT_GAP",
    "SUBOBJECT_GAP_SHORT",
    "UNREACHED_STATES",
]

COVERED_EXECUTIONS = (
    "every execution of main() of the protected inductive harness as written, with at most one call of a claimed "
    "function (spec inductive.functions) per path, satisfies the harness assertions that execute on it"
)
HARNESS_NARROWING = (
    "harness code other than LEANC_ASSUME also narrows the covered states and is not listed (declaration "
    "initialisers; writes before the last LEANC_ASSUME; writes after the first claimed call of main(), before a "
    "later claimed call included; any write in main() when it calls no claimed function directly; branches around "
    "the assertions; helper functions): the listed LEANC_ASSUMEs are an upper bound of the covered states, not the "
    "covered set, so the approver must review the whole harness"
)
UNREACHED_STATES = "states the harness as written does not reach"
SUBOBJECT_GAP = (
    "an access that overflows a member array into a neighbouring field or the padding of the same object (through "
    "pointer arithmetic such as *(p->a + i), a pointer taken from the member such as q = p->a; q[i], a pointer that a "
    "function gets, returns or keeps in memory, also where it gives it to memcpy or strcpy, or the end of the last "
    "array of a struct reached through a pointer, which may be a flexible one) "
    "is not reported: CBMC checks these against the whole object only (an index of the array itself, s.a[i] or p->a[i], "
    "and a library function that gets the array or a local pointer into it are checked against the array)"
)
SUBOBJECT_GAP_SHORT = (
    "accesses through a pointer made from a member array that overflow the array inside its object are not reported"
)
