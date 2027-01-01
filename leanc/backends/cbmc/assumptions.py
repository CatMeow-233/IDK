from __future__ import annotations

from collections.abc import Mapping, Sequence

from leanc.backends.cbmc.bodiless import UNMODELLED_CONSEQUENCE
from leanc.backends.cbmc.compile_flags import CompileFlagTranslation
from leanc.backends.cbmc.loop_remedies import listed_bounds, with_link_names_explained
from leanc.backends.cbmc.static_state import static_state_statement
from leanc.rules.library_models import EXACT_QUOTIENTS, TEXT_ENDS
from leanc.specs.model import InputBound
from leanc.toolchain.context import BackendContext

UNAPPLIED_FLAGS_CONSEQUENCE = (
    "CBMC checks the program without them: strict IEEE-754 floating-point semantics (no fast-math, no FP "
    "contraction), no -m ISA/target features, no optimisation effects, default C semantics for every other "
    "option; behaviour that depends on these flags is not covered"
)
ASSUMPTIONS_BOUND = (
    "the LEANC_ASSUMEs and __VERIFIER_assumes only, an upper bound of the covered states; executions outside them "
    "are not covered"
)
NARROWED_BY_HARNESS_CODE = "the other harness code can still narrow the covered states"
EDITABLE_ASSUMPTIONS = (
    "assumptions in the preprocessed editable sources (they come from protected headers or compile defines, not from the "
    "harness; executions outside them are not covered either)"
)
OWN_MODELS_TEXT = (
    "library functions answered by Lean C's models instead of CBMC's (a comparison returns any value of the right sign "
    "but INT_MIN; memcpy, memmove and memset write the bytes the C library writes, where CBMC's lose some; the others "
    "give every result of the C library, the functions of characters and numbers those of the C locale)"
)
INPUT_BOUND_LABEL = "input bound (as documented in the spec; not compared with the harness, whose code decides the inputs)"
SMALLER_BOUNDS_LABEL = "Lean C chose smaller bounds for some of them, and the same unwinding assertions check these bounds"
MAX_LISTED_PLACES = 20
UNREACHED_CODE_LABEL = "code that no execution reaches, starting at main() of"
UNREACHED_HARNESS_CODE = "an assertion in such harness code holds only because no execution evaluates it"
UNREACHED_CODE_BASIS = (
    "cbmc --cover location, editable sources and harness file; of a line only its first code counts; not recognised: code "
    "after an assumption that blocks every path, code on the line of its function's closing brace, a static function that "
    "nothing refers to, a function with a __CPROVER_HIDE label"
)
WITH_ITS_ASSERTIONS = " - plus every assertion of the approved harness; other properties are not checked"
WITHOUT_A_CLAIM = (
    " - and nothing else: the approved files state no claim about a result (no assertion, no failing exit; printing is none), so a wrong "
    "result would not be reported"
)
TARGET_ENTERED = {
    True: " calling {target}()",
    False: "; no execution enters {target}()",
    None: "; whether an execution enters {target}() was not determined",
}
NATIVE_PATHS_LABEL = "native runs that CBMC must have too"
NATIVE_PATHS_ARE_EVIDENCE = "evidence that CBMC computes the program as the compiled one does, no proof"
NOT_FIXED_BY_THE_PROGRAM = "left out, because the compiled program itself gives other values when its memory lies elsewhere or its unset bytes are others"
NATIVE_REPLAY_LABEL = "native replay of the inputs that CBMC chose for paths through the harness"
NATIVE_REPLAY_IS_EVIDENCE = (
    "without a failed check or a sanitizer report in the compiled program (evidence for these inputs, not a proof that CBMC and "
    "the compiled program agree)"
)
REPLAY_BUILD = "; this program is built with sanitizers and without built-in library functions, which changes what the optimiser does"
REPEATED_IN_THE_OWN_BUILD = (
    "; with the editable sources compiled exactly as the project does (compile.flags as they are, no sanitizers), {finished} of the {inputs} "
    "different inputs that ran to the end did so again"
)
RUNS_NOT_KEPT = "; {runs} more runs came to the end, but their inputs are too large to be kept, so they are not repeated there"
NOT_REPEATED_IN_THE_OWN_BUILD = "; not repeated with the editable sources compiled exactly as the project does ({why})"
ADDRESS_READ_AS_A_NUMBER = (
    "CBMC does not notice when the program reads an address as a number: it takes the place inside the object for it, often 0, the compiled "
    "program the address. these numbers share their bytes with a pointer in a union, so check in the code before each of them that a number was "
    "stored there"
)
NOTHING_REPLAYED = "so nothing was compared with the compiled program"


def _bound_text(bound: InputBound) -> str:
    low, high = bound.min, bound.max
    if low is not None and high is not None:
        constraint = f"{low} <= {bound.name} <= {high}"
    elif low is not None:
        constraint = f"{bound.name} >= {low}"
    elif high is not None:
        constraint = f"{bound.name} <= {high}"
    else:
        return f"{bound.name}: {bound.note}" if bound.note else f"{bound.name}: no explicit bound"
    return constraint + (f" ({bound.note})" if bound.note else "")


def harness_assumptions_statement(harness: str, assumptions: Sequence[str]) -> str:
    if not assumptions:
        return f"harness assumptions of {harness}: none (no LEANC_ASSUME or __VERIFIER_assume; {NARROWED_BY_HARNESS_CODE})"
    return f"harness assumptions of {harness} ({ASSUMPTIONS_BOUND}): " + "; ".join(assumptions)


def _unclassified_text(listed: dict[str, list[str]]) -> str:
    return f"not listed, some could not be classified ({'; '.join(listed['unclassified'])})"


def _listed_assumptions_statement(harness: str, listed: dict[str, list[str]]) -> str:
    if listed["unclassified"]:
        return f"harness assumptions of {harness}: {_unclassified_text(listed)}"
    return harness_assumptions_statement(harness, listed["assumptions"])


def editable_assumptions_statements(listed: dict[str, list[str]]) -> list[str]:
    text = _unclassified_text(listed) if listed["unclassified"] else "; ".join(listed["assumptions"])
    return [f"{EDITABLE_ASSUMPTIONS}: {text}"] if text else []


def _unwinding_statement(ctx: BackendContext, version: str | None, smaller: Mapping[str, int]) -> str:
    verification = ctx.spec.verification
    statement = (
        f"bounded model checking with CBMC {version or '(unknown version)'}: "
        f"every loop / recursion unwound at most {verification.unwind} time(s)"
    )
    if verification.unwindset:
        per_loop = ", ".join(f"{loop}={bound}" for loop, bound in sorted(verification.unwindset.items()))
        statement += f" (per-loop bounds: {per_loop})"
    if smaller:
        statement += f"; {SMALLER_BOUNDS_LABEL}: {with_link_names_explained(listed_bounds(smaller))}"
    return statement + (
        "; unwinding assertions are enabled, so a loop needing more iterations makes the result inconclusive"
    )


def _model_statements(ctx: BackendContext) -> list[str]:
    verification = ctx.spec.verification
    malloc = (
        "malloc model: allocations may fail and then return NULL (--malloc-may-fail --malloc-fail-null)"
        if verification.malloc_may_fail
        else "malloc model: allocations never fail (CBMC default); out-of-memory paths are not explored"
    )
    pointer = (
        f"pointer model: {verification.object_bits} object bits"
        if verification.object_bits
        else "pointer model: CBMC default object bits"
    )
    return [malloc, pointer]


def own_models_statements(functions: Sequence[str]) -> list[str]:
    of_the_program = [name for name in functions if name not in (TEXT_ENDS, *EXACT_QUOTIENTS)]
    return [f"{OWN_MODELS_TEXT}: {', '.join(of_the_program)}"] if of_the_program else []


def _standard_statement(compile_options: CompileFlagTranslation) -> str:
    mode = compile_options.standard_mode
    if mode is None:
        return f"C language standard {compile_options.standard}: no CBMC mode, checked in CBMC's default C11 mode"
    statement = f"C language standard {compile_options.standard}: checked in CBMC's {mode.flag} mode"
    return statement + (f" ({mode.approximation})" if mode.approximation else "")


def _compile_statements(compile_options: CompileFlagTranslation, unapplied_flags: list[str]) -> list[str]:
    statements = [_standard_statement(compile_options)]
    if unapplied_flags:
        statements.append(
            "compile.flags not applied by CBMC: " + ", ".join(unapplied_flags) + f" - {UNAPPLIED_FLAGS_CONSEQUENCE}"
        )
    if compile_options.dropped_defines:
        statements.append(
            "compile define(s) not passed to CBMC because they would disable harness assertions: "
            + ", ".join(compile_options.dropped_defines)
        )
    return statements


def _bodiless_statements(bodiless: dict[str, list[str]]) -> list[str]:
    statements = []
    if bodiless.get("modelled"):
        statements.append(
            "functions without a body modelled by CBMC as built-ins or nondeterministic inputs: "
            + ", ".join(sorted(bodiless["modelled"]))
        )
    if bodiless.get("unmodelled"):
        statements.append(
            "functions without a body NOT modelled by CBMC: "
            + ", ".join(sorted(bodiless["unmodelled"]))
            + f" - {UNMODELLED_CONSEQUENCE}, so no verified verdict is possible"
        )
    return statements


def _shortened(items: list[str]) -> str:
    more = f" (+{len(items) - MAX_LISTED_PLACES} more)" if len(items) > MAX_LISTED_PLACES else ""
    return ", ".join(items[:MAX_LISTED_PLACES]) + more


def _line_ranges(lines: list[int]) -> str:
    ranges: list[list[int]] = []
    for line in lines:
        if ranges and line == ranges[-1][1] + 1:
            ranges[-1][1] = line
        else:
            ranges.append([line, line])
    return _shortened([str(first) if first == last else f"{first}-{last}" for first, last in ranges])


def _unreached_in_file(file: str, functions: list[str], lines: list[int]) -> str:
    parts = [f"function(s) never entered: {', '.join(functions)}"] if functions else []
    parts += [f"line(s) {_line_ranges(lines)}"] if lines else []
    return f"{file} " + "; ".join(parts)


def _unreached_code_statement(harness: str, unreached: dict) -> str:
    label = f"{UNREACHED_CODE_LABEL} {harness}"
    if "not_determined" in unreached:
        return f"{label}: not determined ({unreached['not_determined']})"
    files = [_unreached_in_file(file, **entry) for file, entry in sorted(unreached["files"].items())]
    found = f"at least {'; '.join(files)}" if files else "none found"
    dead_checks = f"; {UNREACHED_HARNESS_CODE}" if harness in unreached["files"] else ""
    return f"{label}: {found}{dead_checks} ({UNREACHED_CODE_BASIS})"


def _finished(runs: dict) -> int:
    return runs["inputs"] - sum(runs["not_completed"].values())


def _not_completed(label: str, runs: dict) -> str:
    reasons = "; ".join(f"{count}: {why}" for why, count in runs["not_completed"].items())
    return f"; {label}: {reasons}" if reasons else ""


def _builds_of_the_replay(own_build: dict) -> str:
    if "not_run" in own_build:
        return REPLAY_BUILD + NOT_REPEATED_IN_THE_OWN_BUILD.format(why=own_build["not_run"])
    not_kept = RUNS_NOT_KEPT.format(runs=own_build["runs_not_kept"]) if own_build["runs_not_kept"] else ""
    repeated = REPEATED_IN_THE_OWN_BUILD.format(finished=_finished(own_build), inputs=own_build["inputs"])
    return f"{REPLAY_BUILD}{repeated}{_not_completed('not completed there', own_build)}{not_kept}"


def native_replay_statement(replay: dict) -> str:
    if "not_run" in replay:
        return f"{NATIVE_REPLAY_LABEL}: not done, {NOTHING_REPLAYED} ({replay['not_run']})"
    copies = replay["changed_copies"]
    counts = f"{_finished(replay) or 'none'} of {replay['inputs']} ran to the end of the harness"
    if copies["inputs"]:
        counts += f", and {_finished(copies) or 'none'} of {copies['inputs']} copies of them that Lean C changed"
        counts += f" ({copies['from_comparisons'] or 'none'} of the copies started were chosen from the comparisons that the program made)"
    evidence = NATIVE_REPLAY_IS_EVIDENCE if _finished(replay) or _finished(copies) else NOTHING_REPLAYED
    stopped = _not_completed("not completed", replay) + _not_completed("changed copies not completed", copies)
    not_reached = ", ".join(replay.get("probes_not_reached", []))
    probes = f"; no run came to the LEANC_REACH at {not_reached}" if not_reached else ""
    return f"{NATIVE_REPLAY_LABEL}: {counts}, {evidence}{_builds_of_the_replay(replay['own_build'])}{probes}{stopped}"


def native_paths_statement(paths: dict) -> str:
    if "not_compared" in paths:
        return f"{NATIVE_PATHS_LABEL}: not compared ({paths['not_compared']})"
    compared = f"{NATIVE_PATHS_LABEL}: {paths['compared']} runs of the compiled program to the end of the harness"
    if paths["missing"]:
        return f"{compared}; CBMC does not have {paths['missing']} of them"
    not_fixed = paths.get("not_fixed", [])
    left_out = f"; {NOT_FIXED_BY_THE_PROGRAM}: {_shortened(not_fixed)}" if not_fixed else ""
    same = "CBMC has each of them, with the same input and the same numbers where Lean C compares them in the harness"
    return f"{compared}; {same}: {NATIVE_PATHS_ARE_EVIDENCE}{left_out}"


def scope_assumptions(
    ctx: BackendContext,
    *,
    version: str | None,
    platform: str | None = None,
    vacuity: dict | None = None,
    bodiless: dict[str, list[str]] | None = None,
    compile_options: CompileFlagTranslation | None = None,
    unapplied_flags: list[str] | None = None,
    harness_assumptions: dict[str, list[str]] | None = None,
    editable_assumptions: dict[str, list[str]] | None = None,
    static_state: list[str] | None = None,
    unmeasured_release: str | None = None,
    unreached_code: dict | None = None,
    target_entered: bool | None = None,
    claims: int | None = None,
    own_models: Sequence[str] = (),
    native_replay: dict | None = None,
    address_reads: Sequence[str] = (),
    smaller_bounds: Mapping[str, int] | None = None,
    native_paths: dict | None = None,
) -> list[str]:
    verification = ctx.spec.verification
    statements = [
        _unwinding_statement(ctx, version, smaller_bounds or {}),
        "checked property classes: "
        + ", ".join(ctx.spec.effective_cbmc_checks())
        + (WITHOUT_A_CLAIM if claims == 0 else WITH_ITS_ASSERTIONS),
        (
            f"inputs as constrained by the approved harness {verification.harness} (its code and its LEANC_ASSUME preconditions)"
            f"{TARGET_ENTERED[target_entered].format(target=ctx.spec.target.function)}; executions outside these constraints are not covered"
        ),
    ]
    if unmeasured_release:
        statements.append(unmeasured_release)
    if harness_assumptions is not None:
        statements.append(_listed_assumptions_statement(verification.harness, harness_assumptions))
    if editable_assumptions is not None:
        statements += editable_assumptions_statements(editable_assumptions)
    statements += [f"{INPUT_BOUND_LABEL}: {_bound_text(bound)}" for bound in verification.input_bounds]
    if static_state:
        statements.append(static_state_statement(static_state))
    if address_reads:
        statements.append(f"{ADDRESS_READ_AS_A_NUMBER}: {_shortened(list(address_reads))}")
    statements += _model_statements(ctx) + own_models_statements(own_models)
    if platform:
        statements.append(f"C semantics as modelled by CBMC for {platform}")
    if vacuity is not None and vacuity.get("status") == "ok":
        probe_count = len(vacuity.get("properties") or vacuity.get("probes") or {})
        statements.append(f"non-vacuity: all {probe_count} LEANC_REACH probe(s) of the harness are reachable")
    if unreached_code is not None:
        statements.append(_unreached_code_statement(verification.harness, unreached_code))
    if native_replay is not None:
        statements.append(native_replay_statement(native_replay))
    if native_paths is not None:
        statements.append(native_paths_statement(native_paths))
    statements += _bodiless_statements(bodiless or {})
    if compile_options is not None:
        statements += _compile_statements(compile_options, list(unapplied_flags or []))
    return statements
