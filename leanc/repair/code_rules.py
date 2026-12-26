from __future__ import annotations

from leanc.repair.policy import CONTRACTS_ONLY_RULE, INDUCTIVE_CODE_EDIT_RULE, RULES
from leanc.rules.acsl import ACSL_RULES
from leanc.rules.c_names import LIBRARY_FUNCTIONS_WITH_CBMC_MODEL, LIBRARY_FUNCTIONS_WITHOUT_CBMC_MODEL
from leanc.rules.lean_rules import LEAN_RULES
from leanc.rules.loop_contracts import LOOP_CONTRACT_RULES
from leanc.rules.optional_checks import WAYS_TO_KEEP_AN_INTENDED_RESULT
from leanc.specs.model import INDUCTIVE_GATE, Spec

RULES_ABOUT_AN_EDIT = frozenset({"FILE_DELETED", "NO_CHANGE", "TOO_LARGE"})
WRITING_ADVICE = (
    f"Of the C library call only: {', '.join(sorted(LIBRARY_FUNCTIONS_WITH_CBMC_MODEL))}; assert(), errno, stdout and "
    f"stderr may be used too. CBMC has no body for {', '.join(sorted(LIBRARY_FUNCTIONS_WITHOUT_CBMC_MODEL))}: a call "
    "keeps the cbmc gate from passing. Every other library function is refused unless a protected header's own macro or "
    "static inline helper calls it. The <ctype.h> functions take an unsigned char: write isdigit((unsigned char)c). atoi "
    "is undefined for a number that does not fit an int: use strtol where the text may hold one.",
    "Make every helper function static unless a protected header declares it.",
    "No variable-length arrays: pass an array of run-time size as a flat pointer and its sizes, not as T a[n][k].",
)
CBMC_ADVICE = (
    "Code that CBMC computes otherwise than the build is refused. Give printf, fprintf, snprintf and sprintf a literal format "
    "and arguments of the types it reads; snprintf and sprintf write only d, i, u, x, X, o, c, s and p, and no part of the "
    "text may come from the buffer they write. Never convert a pointer to an integer. Compare structs member by member, not "
    "with memcmp. Check the range of a floating-point value before it becomes an integer, and write n = n + x instead of "
    "n += x when only x is floating-point. An overflow built-in needs a result type that holds every value of both operands. "
    "Store a returned struct in a variable before you take a pointer into it. Check that a floating-point divisor is not close to zero "
    "before you divide. "
    "Declare a variable before any goto or switch that jumps past its declaration."
)
INDUCTIVE_ADVICE = (
    "In a loop that has a contract, write memory by an index from a pointer the loop does not change (base[i] = x, not *at++ = x), and "
    "read through a moving pointer only once before it moves. Give every pointer a value where you declare it. Do not call snprintf or "
    "sprintf, and give %s in printf only string literals: print other strings with fputs."
)
OPTIONAL_CHECK_ADVICE = {
    "conversion": "This spec enables the `conversion` check: a cast that changes the value is a violation, and `s.n = s.n + 1` must be "
    "written instead of `s.n++` or `s.n += 1` when s.n is a bit-field. If the changed value is "
    f"intended, {WAYS_TO_KEEP_AN_INTENDED_RESULT['conversion']}.",
    "unsigned-overflow": "This spec enables the `unsigned-overflow` check: unsigned wrap-around is a violation, also "
    "in `-x`, `-1u` and `while (n--)`: test n before you decrement it. If the wrap-around is intended, "
    f"{WAYS_TO_KEEP_AN_INTENDED_RESULT['unsigned-overflow']}.",
}


def _rules_not_shown(spec: Spec, generation: bool) -> set[str]:
    hidden = {CONTRACTS_ONLY_RULE}
    if generation:
        hidden |= RULES_ABOUT_AN_EDIT
    if "wp" not in spec.gates:
        hidden |= ACSL_RULES.keys()
    if generation or spec.lean is None:
        hidden |= LEAN_RULES.keys()
    if generation or INDUCTIVE_GATE not in spec.gates:
        hidden |= {INDUCTIVE_CODE_EDIT_RULE, *LOOP_CONTRACT_RULES}
    return hidden


def code_rules(spec: Spec, *, generation: bool) -> tuple[str, ...]:
    if spec.language.is_cpp:
        return ()
    hidden = _rules_not_shown(spec, generation)
    checks = spec.effective_cbmc_checks() if "cbmc" in spec.gates else []
    advice = [CBMC_ADVICE] if "cbmc" in spec.gates else []
    advice += [INDUCTIVE_ADVICE] if INDUCTIVE_GATE in spec.gates else []
    advice += [text for check, text in OPTIONAL_CHECK_ADVICE.items() if check in checks]
    return (*WRITING_ADVICE, *advice, *(f"{rule}: {text}" for rule, text in RULES.items() if rule not in hidden))
