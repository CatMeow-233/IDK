from __future__ import annotations

from collections.abc import Sequence

from leanc.backends.cbmc.bodiless import UNMODELLED_CONSEQUENCE
from leanc.backends.cbmc.compile_flags import CompileFlagTranslation
from leanc.backends.cbmc.static_state import static_state_statement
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
INPUT_BOUND_LABEL = "input bound (as documented in the spec; not compared with the harness, whose code decides the inputs)"
MAX_LISTED_PLACES = 20
CONSTANT_FALSE_LIMIT = (
    "no execution reaches the assertion itself, but a check written as if (!c) assert(0) looks the same as a line meant "
    "to be unreachable, so whether such a check is ever evaluated is not shown"
)
UNREFERENCED_STATIC_LIMIT = "assertions in a static function that nothing refers to are not counted"
ASSERTION_REACH_LIMITS = f"whether the premise of an implication inside an assertion ever holds is not checked; {UNREFERENCED_STATIC_LIMIT}"
UNREACHED_CODE_LABEL = "editable code never reached from"
UNREACHED_CODE_BASIS = (
    "cbmc --cover location; code after an assumption that blocks every path is not recognised, and a static function "
    "that nothing refers to is not listed"
)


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


def _listed_assumptions_statement(harness: str, listed: dict[str, list[str]]) -> str:
    if listed["unclassified"]:
        return f"harness assumptions of {harness}: not listed, some could not be classified ({'; '.join(listed['unclassified'])})"
    return harness_assumptions_statement(harness, listed["assumptions"])


def _unwinding_statement(ctx: BackendContext, version: str | None) -> str:
    verification = ctx.spec.verification
    statement = (
        f"bounded model checking with CBMC {version or '(unknown version)'}: "
        f"every loop / recursion unwound at most {verification.unwind} time(s)"
    )
    if verification.unwindset:
        per_loop = ", ".join(f"{loop}={bound}" for loop, bound in sorted(verification.unwindset.items()))
        statement += f" (per-loop bounds: {per_loop})"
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


def _assertion_statement(harness: str, assertions: dict) -> str:
    reached, constant_false = assertions["reached"], assertions["constant_false"]
    marked = f"; {len(constant_false)} with a constant-false condition ({_shortened(constant_false)}): {CONSTANT_FALSE_LIMIT}" if constant_false else ""
    if reached:
        return f"assertions of {harness}: {reached} are each reached by at least one execution{marked}; {ASSERTION_REACH_LIMITS}"
    alone = "" if constant_false else ", so only the property classes above were checked"
    return f"assertions of {harness}: none is reached by an execution{alone}{marked}; {UNREFERENCED_STATIC_LIMIT}"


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
    return f"{label}: " + (f"at least {'; '.join(files)}" if files else "none found") + f" ({UNREACHED_CODE_BASIS})"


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
    static_state: list[str] | None = None,
    unmeasured_release: str | None = None,
    unreached_code: dict | None = None,
) -> list[str]:
    verification = ctx.spec.verification
    statements = [
        _unwinding_statement(ctx, version),
        "checked property classes: "
        + ", ".join(ctx.spec.effective_cbmc_checks())
        + " - plus every assertion of the approved harness; other properties are not checked",
        (
            f"inputs as constrained by the approved harness {verification.harness} (its code and its LEANC_ASSUME preconditions) "
            f"calling {ctx.spec.target.function}(); executions outside these constraints are not covered"
        ),
    ]
    if unmeasured_release:
        statements.append(unmeasured_release)
    if harness_assumptions is not None:
        statements.append(_listed_assumptions_statement(verification.harness, harness_assumptions))
    statements += [f"{INPUT_BOUND_LABEL}: {_bound_text(bound)}" for bound in verification.input_bounds]
    if static_state:
        statements.append(static_state_statement(static_state))
    statements += _model_statements(ctx)
    if platform:
        statements.append(f"C semantics as modelled by CBMC for {platform}")
    if vacuity is not None and vacuity.get("status") == "ok":
        probe_count = len(vacuity.get("properties") or vacuity.get("probes") or {})
        statements.append(f"non-vacuity: all {probe_count} LEANC_REACH probe(s) of the harness are reachable")
        if "assertions" in vacuity:
            statements.append(_assertion_statement(verification.harness, vacuity["assertions"]))
    if unreached_code is not None:
        statements.append(_unreached_code_statement(verification.harness, unreached_code))
    statements += _bodiless_statements(bodiless or {})
    if compile_options is not None:
        statements += _compile_statements(compile_options, list(unapplied_flags or []))
    return statements
