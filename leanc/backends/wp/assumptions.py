from __future__ import annotations

from leanc.backends.wp.argv import MEMORY_MODEL, RTE_CLASSES, SMOKE_TEST_TIMEOUT_S
from leanc.backends.wp.compile_flags import FRAMA_C_STANDARD, WpCompileFlags
from leanc.backends.wp.cpu_limited_provers import SMOKE_TEST_CPU_LIMIT_S
from leanc.backends.wp.verdict import excerpt
from leanc.foundation.status import Outcome
from leanc.specs.compile_options import requested_standard
from leanc.specs.model import Spec
from leanc.toolchain.context import BackendContext
from leanc.toolchain.framac import unmeasured_framac_release

WHY3_VERSION_PREFIX = "Why3 platform, version "
NOT_CHECKED_BY_RTE = (
    "reads of uninitialised memory, pointer alignment (\\aligned), function-pointer validity, subtraction and comparison "
    "of pointers into different objects"
)
CHECKS_WITHOUT_A_GUARD = ("memory-leak", "pointer-primitive", "enum-range")
NOT_PROVED_CLAUSES = "\\from, allocates and frees clauses, global and type invariants"
MACHINE_MODEL_FACTS = "32-bit int, 64-bit long and pointers, signed char, little-endian"
DUMP_MACHINE_DESCRIPTION = "clang -dumpmachine"
ASSUMED_WITHOUT_PROOF = "ASSUMED WITHOUT PROOF and visible to the proof"
ADMITTED_BY_THE_CORRECTIONS = (
    f"{ASSUMED_WITHOUT_PROOF}, by Lean C's corrections of WP: a local variable that is not static and whose address the code "
    "takes is no object before the call of its function"
)
UNDEFINED_LOGIC_READS_NOTHING = (
    "a predicate or logic function declared there without a definition and without a reads clause is taken not to depend "
    "on the memory its pointer arguments point to"
)
FRAMA_C_WARNING = "Frama-C warned, and the proof may rest on it"
UNAPPLIED_FLAGS_CONSEQUENCE = (
    "Frama-C preprocesses with its own machdep, C11, the include directories and compile.defines only; "
    "behaviour that depends on these flags is not covered by the proof"
)


def _no_guarantee(target: str, outcome: Outcome) -> list[str]:
    return [
        f"Frama-C/WP did not establish the approved contract of {target}() (outcome {outcome.value}): "
        "no deductive guarantee is claimed"
    ]


def _model_only_proof(spec: Spec, compile_flags: WpCompileFlags, outcome: Outcome) -> list[str]:
    unapplied = compile_flags.not_applied
    return [
        f"Frama-C/WP proved the approved contract of {spec.target.function}() only under Frama-C's own model "
        f"(outcome {outcome.value}): compile.flags not applied by Frama-C ({', '.join(unapplied)}) change the "
        "semantics of the built program, so no deductive guarantee is claimed for it"
    ]


def _requested_but_not_checked(spec: Spec) -> str:
    named = [check for check in spec.effective_cbmc_checks() if check in CHECKS_WITHOUT_A_GUARD]
    return f", and these checks that the spec asks for: {', '.join(named)}" if named else ""


def _termination_scope(require_termination: bool) -> str:
    if require_termination:
        return "total correctness: termination was required and proved (terminates / loop variants / decreases)"
    return (
        "partial correctness only: termination is NOT proved (wp.require_termination is false); a "
        "non-terminating execution satisfies the contract vacuously"
    )


def _assumed_contracts_scope(generated_clauses: list[str]) -> str:
    generated = (
        " (default exits/terminates clauses generated for: " + ", ".join(generated_clauses) + ")"
        if generated_clauses
        else ""
    )
    return (
        "calls of functions without a body rest on the ACSL contracts of those functions (Frama-C's libc or a "
        "protected header), which are assumed, not proved" + generated + "; logic definitions of the protected headers "
        f"are taken as written, and {UNDEFINED_LOGIC_READS_NOTHING}"
    )


def _described(item: dict) -> str:
    return f"{item['label']}: {item['text']}" if item["function"] else item["label"]


def assumed_property_statements(listing: dict, generated_clauses: list[str], warnings: list[str]) -> list[str]:
    warned = [f"{FRAMA_C_WARNING}: {warning}" for warning in warnings]
    if listing["problem"]:
        return [
            *warned,
            f"the ACSL properties Frama-C assumes without proof could not be listed ({listing['problem']}): read the "
            "protected headers for axioms, imported modules, admitted clauses, inline assembly and contracts of "
            "functions without a body",
        ]
    owners = dict.fromkeys(item["function"] for item in listing["project"])
    statements = warned + [
        f"{ASSUMED_WITHOUT_PROOF}, {f'{owner}()' if owner else 'global annotations'}: "
        + "; ".join(_described(item) for item in listing["project"] if item["function"] == owner)
        for owner in owners
    ]
    if listing["imported_modules"]:
        statements.append(f"{ASSUMED_WITHOUT_PROOF}, the axioms of imported modules: " + "; ".join(listing["imported_modules"]))
    if listing["inline_assembly"]:
        statements.append(
            f"{ASSUMED_WITHOUT_PROOF}, inline assembly changes only the outputs in its operand list: "
            + "; ".join(listing["inline_assembly"])
        )
    library = listing["frama_c_headers"]
    if library:
        functions = ", ".join(dict.fromkeys(item["function"] for item in library if item["function"])) or "none"
        axioms = sum(item["function"] is None for item in library)
        statements.append(
            f"{ASSUMED_WITHOUT_PROOF}, from Frama-C's own headers: the contracts of {functions}; {axioms} axiom(s) (all "
            "listed in the wp stage's details.assumed_properties)"
        )
    if not statements and not generated_clauses:
        return [
            f"{ASSUMED_WITHOUT_PROOF}, beside that clause (axioms, imported modules, other admitted clauses, inline assembly, "
            "contracts of functions without a body): none"
        ]
    return statements


def _non_vacuity_evidence(smoke_tests: dict) -> str:
    return (
        f"non-vacuity (best effort): all {smoke_tests.get('total', 0)} WP smoke tests passed - the provers found no "
        "inconsistent precondition, behaviour assumption, dead code or dead loop, neither within "
        f"{SMOKE_TEST_TIMEOUT_S} s per prover per smoke test (a fixed limit; wp.prover_timeout_s does not apply to "
        f"smoke tests) nor when each prover repeated every smoke test with {SMOKE_TEST_CPU_LIMIT_S} s of CPU time, which "
        "waiting on a busy machine does not use up; a contradiction that takes a prover longer, or that it cannot "
        "derive, is not found"
    )


def precondition_statement(target: str, witness: dict) -> str:
    requires = witness["requires_clauses"]
    if requires == 0:
        return f"precondition: the approved contract of {target}() has no requires clause, so every call satisfies it"
    if witness["problem"] is not None:
        return (
            f"precondition NOT witnessed: no test case is known to call {target}() with every requires clause true "
            f"({witness['problem']}); this does not show that the contract is contradictory and does not block the pass: "
            "check that a legal call exists"
        )
    cases = excerpt([case["case"] for case in witness["cases"] if case["problem"] is None])
    return (
        f"precondition witnessed (evidence, not proof): the approved test cases {cases} call {target}(), every requires "
        f"clause that applies to their calls is true, and together they evaluate all {requires} (Frama-C's E-ACSL, in a "
        "separate gcc build of the test driver and the editable code)"
    )


def replay_statement(target: str, replay: dict) -> str:
    if replay["calls"] == 0:
        return f"the proof NOT compared with native runs ({replay['problem'] or 'no generated call returned'}); this does not block the pass"
    sanitizers = (
        f"AddressSanitizer and UndefinedBehaviorSanitizer reported nothing in {replay['calls_with_sanitizers']} such calls of a second build"
        if replay["problem"] is None
        else f"the calls did not run with AddressSanitizer and UndefinedBehaviorSanitizer ({replay['problem']})"
    )
    return (
        f"the proof compared with native runs (evidence, not proof): {replay['calls']} generated calls of {target}() that satisfy every "
        f"requires clause ended, {replay['doubt'] or 'no annotation that E-ACSL evaluates was false'} (in them it evaluated "
        f"{replay['ensures_evaluated']} of the {replay['ensures']} ensures clauses of the approved contract), and {sanitizers}"
    )


def _build_standard(spec: Spec) -> str:
    return requested_standard(spec.compile.flags) or spec.language.standard


def _build_target_statement(compile_flags: WpCompileFlags) -> str:
    details = compile_flags.details()
    target = compile_flags.build_target
    described = f"{target.triple} ({DUMP_MACHINE_DESCRIPTION})" if target.triple else f"unknown ({target.problem})"
    return (
        f"build target {described}: {details['build_char_signedness']} char; Frama-C machdep "
        f"{compile_flags.machdep}: {details['machdep_char_signedness']} char"
    )


def compile_statements(spec: Spec, compile_flags: WpCompileFlags) -> list[str]:
    statements = [_build_target_statement(compile_flags)]
    standard = _build_standard(spec)
    if standard != FRAMA_C_STANDARD:
        statements.append(
            f"C language standard {standard}: Frama-C preprocesses and parses the code as {FRAMA_C_STANDARD}"
        )
    unapplied = compile_flags.not_applied
    if unapplied:
        statements.append(
            "compile.flags not applied by Frama-C: " + ", ".join(unapplied) + f" - {UNAPPLIED_FLAGS_CONSEQUENCE}"
        )
    return statements


def wp_assumptions(
    ctx: BackendContext, details: dict, compile_flags: WpCompileFlags, outcome: Outcome, model_outcome: Outcome
) -> list[str]:
    spec = ctx.spec
    wp = spec.wp
    target = spec.target.function
    if outcome is not Outcome.PASS and model_outcome is Outcome.PASS:
        return _model_only_proof(spec, compile_flags, outcome) + compile_statements(spec, compile_flags)
    if outcome is not Outcome.PASS:
        return _no_guarantee(target, outcome)
    contracts = ", ".join(f"{c['file']}:{c['line']}" for c in details.get("contract", [])) or "?"
    provers = ", ".join(f"{p} {details['prover_versions'].get(p) or ''}".strip() for p in wp.provers)
    generated_clauses = details.get("library_functions_with_generated_clauses") or []
    why3_version = (details.get("why3_version") or "?").replace(WHY3_VERSION_PREFIX, "")
    statements = [
        f"deductive proof with Frama-C {details.get('frama_c_version') or '?'} / WP with Lean C's corrections loaded (Why3 "
        f"{why3_version}; provers: {provers}; "
        f"{details.get('prover_timeout_s')} s per goal) of the approved ACSL contract of {target}() ({contracts}) "
        "for ALL inputs satisfying its preconditions - unbounded, no input-size or loop bound",
        "absence of runtime errors for all such inputs, as encoded by Frama-C's RTE guards (-wp-rte): "
        + ", ".join(details.get("rte_checks") or RTE_CLASSES)
        + f"; NOT checked: {NOT_CHECKED_BY_RTE}{_requested_but_not_checked(spec)}",
        _termination_scope(wp.require_termination),
        f"under WP's memory model {MEMORY_MODEL} (memory is accessed through its declared types: pointers to different "
        "scalar types, a char pointer included, are taken never to reach the same memory; no other separation of pointers is "
        "assumed that the contracts do not state) and Frama-C's machine model "
        f"{details.get('machdep')} ({MACHINE_MODEL_FACTS})",
        f"not proved although a protected header may state them: {NOT_PROVED_CLAUSES}",
        _assumed_contracts_scope(generated_clauses),
        ADMITTED_BY_THE_CORRECTIONS,
        *assumed_property_statements(details["assumed_properties"], generated_clauses, details["other_warnings"]),
        "loop invariants, loop variants, assertions and helper-function contracts written in the editable sources "
        "are proof obligations (all proved), not assumptions",
        _non_vacuity_evidence(details.get("smoke_tests") or {}),
        precondition_statement(target, details["precondition_witness"]),
        replay_statement(target, details["contract_replay"]),
        "the result concerns the C source as preprocessed and parsed by Frama-C with its own C library headers: the "
        "project text and the sizes it spells equal the build's, but the values of library macros (SOMAXCONN is 128 "
        "there and 4096 in glibc) and the width and signedness of library types (clock_t is an unsigned 32-bit type there "
        "and a signed 64-bit type in glibc) are those headers'; compiler correctness and the platform's actual libc are "
        "outside its scope",
    ]
    statements += compile_statements(spec, compile_flags)
    unmeasured = unmeasured_framac_release(details.get("frama_c_version"))
    statements += [unmeasured] if unmeasured else []
    return statements
