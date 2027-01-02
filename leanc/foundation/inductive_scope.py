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
    "an access that overflows a member array into a neighbouring field or the padding of the same object is not reported "
    "where Lean C does not know the array that the pointer comes from: the program reads or writes an element through a "
    "pointer that it keeps in memory, in an integer, in a static variable or in a variable whose address it takes, that it "
    "casts to a struct pointer (or another value of the same variable) or passes through a function pointer or a variable "
    "argument list, or in an expression with a compound literal; nor is a library function that is called through a "
    "function pointer, a library call through a pointer that the program changes as a number, a library call other than "
    "strcat and strncat through a pointer kept in memory, if the program reads it as a pointer to a struct or also "
    "keeps a pointer into the same array that it made from something else (the bytes of the whole struct, another member of "
    "a union), or if the call starts at the end of the array, where another stored pointer points too, "
    "a step from one row of a table into another, the end of the last array of a struct with the length [], [0] or [1] "
    "reached through a pointer, which may be a flexible one, or an access that leaves a member that is no array: CBMC "
    "checks these against the whole object only (an index of the array itself, s.a[i] or p->a[i], accesses through an "
    "expression, a local pointer, a parameter or the result of a function that was made from it, and library calls are "
    "checked against the array)"
)
SUBOBJECT_GAP_SHORT = (
    "elements beyond a member array inside its object are not reported where the pointer was kept in memory or went "
    "through a struct pointer"
)
