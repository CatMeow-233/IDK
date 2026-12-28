from __future__ import annotations

import re
import struct
from collections.abc import Sequence
from dataclasses import dataclass, replace
from itertools import combinations

from leanc.backends.cbmc.argv import JSON_OUTPUT, build_cbmc_argv
from leanc.backends.cbmc.execution import STAGE, TOOL, auxiliary_run_problem, snapshot_cwd
from leanc.backends.cbmc.gate_state import CbmcGate
from leanc.backends.cbmc.native_replay import Replayed
from leanc.backends.cbmc.output import PROPERTY_HOLDS, PROPERTY_VIOLATED
from leanc.backends.cbmc.program_inputs import ProgramInputs, with_looks_in_the_harness
from leanc.backends.cbmc.replay_harness import ReplayHarness
from leanc.backends.cbmc.replay_request import NativeRun
from leanc.foundation.models import Diagnostic, Location
from leanc.rules.clang_tree import INTEGERS
from leanc.rules.enum_operands import clang_view
from leanc.rules.harness_looks import (
    FLOAT_INPUT, FLOATS, INPUT, LOOK_DECLARATIONS, LOOKED_AT, LOOKED_AT_FLOAT, Look, input_noted, looks_in_the_harness,
)
from leanc.rules.inserted_checks import INSERTED_PREFIX

__all__ = ["DETAIL_KEY", "MISSING", "NOT_COMPARED", "RULE_ID", "missing_native_run"]

DETAIL_KEY = "native_paths"
RULE_ID = "native-path"
LOG_NAME = "native paths"
MOST_RUNS, PAIRED_NUMBERS = 16, 8
MAX_LISTED_VALUES = 6
LEAST_TIMEOUT_S = 3.0
LEAST_SHARE_S, SHARE, OTHER_TOOLS_S = 0.5, 0.25, 3.5
COST_BESIDE_THE_VACUITY_RUN = 1.3
COMPARED, MISSING, NOT_COMPARED = "compared", "missing", "not_compared"
ADDRESSES = range(5 << 44, 8 << 44)
NOT_A_NUMBER = 0x7FF8000000000000
NOWHERE = -1
WORD_BITS, TURN, PLACE_SHIFT = 64, 7, 40
WORD = 1 << WORD_BITS
ANY_INPUT = f"__VERIFIER_nondet_{INSERTED_PREFIX}"
ANSWER_RE = re.compile(
    rf"^\[{LOOKED_AT}\.assertion\.(?P<number>[0-9]+)\] .*: (?P<status>{PROPERTY_HOLDS}|{PROPERTY_VIOLATED})$", re.M
)
RUN, LEFT_THE_PATH, INPUTS_READ, SEEN, FUNCTIONS, INPUTS = (
    f"{INSERTED_PREFIX}{name}" for name in ("run", "left_the_path", "inputs_read", "seen", "functions", "inputs")
)
FLOAT_AS_BITS = f"""static long long {INSERTED_PREFIX}bits(double value)
{{
__CPROVER_HIDE:;
    union {{ double number; long long bits; }} seen;
    seen.number = value;
    return value != value ? {NOT_A_NUMBER}ll : value == 0 ? 0 : seen.bits;
}}
"""
NOT_REPLAYED = "the harness was not replayed"
CALLS_IN_ANOTHER_ORDER = "the harness calls functions on both sides of an assignment, whose order CBMC and clang choose differently"
OTHER_NUMBERS = "clang and CBMC read different numbers in the harness"
TOO_EXPENSIVE = (
    "the comparison takes about as long as the vacuity run ({vacuity_s:.1f} s), more than a quarter of the CPU time of the other runs of this gate"
)
NOTHING_LOOKED_AT = (
    "no run of the compiled program to the end of the harness has a number to compare: a variable of the harness at a LEANC_REACH, or a number "
    "in an assertion"
)
MISSING_RUN = (
    "CBMC and the compiled program disagree: with {inputs} the compiled program runs to the end of the harness, and `{code}` is {value} at "
    "{place}; CBMC has no run with this input and this value, so its answer does not cover this program"
)


def _literal(value: int) -> str:
    signed = value % WORD - (WORD if value % WORD >= WORD // 2 else 0)
    return f"{signed}ll" if signed > -WORD // 2 else f"({signed + 1}ll - 1)"


def _table(name: str, rows: Sequence[Sequence[int]]) -> str:
    length = max(1, *map(len, rows))
    filled = ("{" + ", ".join(map(_literal, (*row, *[NOWHERE] * (length - len(row))))) + "}" for row in rows)
    return f"static const long long {name}[{len(rows)}][{length}] = {{{', '.join(filled)}}};\n"


def _digest(looks: Sequence[tuple[int, int]]) -> int:
    seen = 0
    for place, value in looks:
        turned = seen << TURN | seen >> (WORD_BITS - TURN)
        seen = (turned ^ (place + 1) << PLACE_SHIFT ^ value) % WORD
    return seen


def _definitions(runs: Sequence[NativeRun]) -> str:
    functions = [[function for function, _ in run.inputs] for run in runs]
    inputs = [[value for _, value in run.inputs] for run in runs]
    ends = "".join(
        f'    __CPROVER_assert({LEFT_THE_PATH} || {RUN} != {number} || {SEEN} != {_digest(run.looks)}ull, "native run {number}");\n'
        for number, run in enumerate(runs)
    )
    return f"""extern unsigned {RUN};
static _Bool {LEFT_THE_PATH};
static unsigned {INPUTS_READ};
static unsigned long long {SEEN};
{_table(FUNCTIONS, functions)}{_table(INPUTS, inputs)}{FLOAT_AS_BITS}
void {INPUT}(unsigned function, long long value)
{{
__CPROVER_HIDE:;
    if ({INPUTS_READ} < {max(map(len, inputs))} && {FUNCTIONS}[{RUN}][{INPUTS_READ}] != {NOWHERE})
        {LEFT_THE_PATH} = {LEFT_THE_PATH} || {FUNCTIONS}[{RUN}][{INPUTS_READ}] != function || {INPUTS}[{RUN}][{INPUTS_READ}] != value;
    {INPUTS_READ}++;
}}
void {FLOAT_INPUT}(unsigned function, double value)
{{
__CPROVER_HIDE:;
    {INPUT}(function, {INSERTED_PREFIX}bits(value));
}}
long long {LOOKED_AT}(unsigned place, long long value)
{{
__CPROVER_HIDE:;
    {SEEN} = ({SEEN} << {TURN} | {SEEN} >> {WORD_BITS - TURN}) ^ (unsigned long long)(place + 1) << {PLACE_SHIFT} ^ (unsigned long long)value;
{ends}    return value;
}}
double {LOOKED_AT_FLOAT}(unsigned place, double value)
{{
__CPROVER_HIDE:;
    {LOOKED_AT}(place, {INSERTED_PREFIX}bits(value));
    return value;
}}
"""


def _input_functions(harness: ReplayHarness) -> str:
    return "\n" + "".join(
        f"__typeof__({name}()) {ANY_INPUT}{number}(void); __typeof__({name}()) {name}(void) {{ __typeof__({name}()) value = {ANY_INPUT}{number}(); "
        f"{input_noted(number, harness.input_types[number])}return value; }}\n"
        for name, number in harness.sites.functions.items()
        if number in harness.input_types
    )


def _kinds_of_numbers(run: NativeRun) -> set[tuple]:
    inputs = [(INPUTS, at, value) for at, (_, value) in enumerate(run.inputs)]
    looks = [(SEEN, place, value) for place, value in run.looks]
    kinds = [(name, at, value if value < 2 else 1 + value.bit_length()) for name, at, value in (*inputs, *looks)]
    return {*kinds, *combinations((*kinds[: min(len(inputs), PAIRED_NUMBERS)], *kinds[len(inputs) :][:PAIRED_NUMBERS]), 2)}


def _runs_to_look_for(runs: Sequence[NativeRun], most: int) -> list[NativeRun]:
    without_addresses = [run for run in runs if not any(value in ADDRESSES for _, value in (*run.inputs, *run.looks))]
    different = {(run.inputs, run.looks): run for run in reversed(without_addresses)}.values()
    left = [(run, _kinds_of_numbers(run)) for run in reversed(different)]
    chosen: list[NativeRun] = []
    known: set[tuple] = set()
    while left and len(chosen) < most:
        own = [found for found in left if not found[0].is_copy] if len(chosen) < most // 2 else []
        best = max(own or left, key=lambda found: len(found[1] - known))
        left.remove(best)
        chosen.append(best[0])
        known |= best[1]
    return chosen


@dataclass(frozen=True)
class _Comparison:
    gate: CbmcGate
    judged: ProgramInputs
    harness: ReplayHarness
    looks: Sequence[Look]
    runs: Sequence[NativeRun]

    def missing_runs(self) -> list[NativeRun] | str:
        ctx = self.gate.ctx
        limits = replace(self.gate.limits, timeout_s=min(self.gate.limits.timeout_s, max(LEAST_TIMEOUT_S, _share_s(self.gate))))
        wraps = tuple(look.wrap(number) for number, look in enumerate(self.looks))
        texts = with_looks_in_the_harness(ctx, self.judged, wraps, f"{LOOK_DECLARATIONS}\n", _input_functions(self.harness), _definitions(self.runs))
        selected = [f"{LOOKED_AT}.assertion.{number + 1}" for number in range(len(self.runs))]
        argv = [argument for argument in build_cbmc_argv(ctx, mode="vacuity", inputs=texts, selected=selected) if argument != JSON_OUTPUT]
        proc = ctx.run(argv, limits=limits, cwd=snapshot_cwd(ctx))
        self.gate.invocations.append(proc.to_invocation(TOOL, ctx.run_dir, ctx.log_name(STAGE, LOG_NAME)))
        answers = {int(answer["number"]) - 1: answer["status"] for answer in ANSWER_RE.finditer(proc.stdout)}
        if answers.keys() != set(range(len(self.runs))):
            problem = auxiliary_run_problem(f"CBMC ({LOG_NAME} run)", proc, limits)
            return problem.summary if problem else f"CBMC ({LOG_NAME} run) gave no answer for every run"
        return [run for number, run in enumerate(self.runs) if answers[number] == PROPERTY_HOLDS]

    def number_that_cbmc_lacks(self, run: NativeRun) -> tuple[int, int]:
        prefixes = [replace(run, looks=run.looks[:length]) for length in range(1, len(run.looks) + 1)]
        missing = replace(self, runs=prefixes).missing_runs()
        return missing[0].looks[-1] if missing and isinstance(missing, list) else run.looks[-1]

    def disagreement(self, run: NativeRun) -> Diagnostic:
        names = {number: name for name, number in self.harness.sites.functions.items()}
        inputs = [f"{names[number]}()={_shown(value, self.harness.input_types[number])}" for number, value in run.inputs]
        place, value = self.number_that_cbmc_lacks(run)
        look = self.looks[place]
        location = Location(file=look.file, line=look.line)
        message = MISSING_RUN.format(inputs=_listed(inputs), code=look.code, value=_shown(value, look.type), place=location.short())
        return Diagnostic(tool=TOOL, rule_id=RULE_ID, severity="error", message=message, location=location)


def _share_s(gate: CbmcGate) -> float:
    return max(LEAST_SHARE_S, SHARE * (OTHER_TOOLS_S + sum(run.proc.cpu_s for run in gate.runs.values())))


def _shown(value: int, type_: str) -> str:
    if type_ in FLOATS:
        return repr(struct.unpack("<d", struct.pack("<Q", value % WORD))[0])
    kind = INTEGERS.get(type_)
    return str(value % (1 << kind.bits) if kind and not kind.signed else (value + WORD // 2) % WORD - WORD // 2)


def _listed(inputs: Sequence[str]) -> str:
    more = [f"and {len(inputs) - MAX_LISTED_VALUES} more"] if len(inputs) > MAX_LISTED_VALUES else []
    return ", ".join([*inputs[:MAX_LISTED_VALUES], *more]) or "no input"


def _comparison(gate: CbmcGate, judged: ProgramInputs, replayed: Replayed) -> _Comparison | str:
    harness = replayed.harness
    if harness is None or not judged.trees:
        return NOT_REPLAYED
    if not harness.sites.in_order:
        return CALLS_IN_ANOTHER_ORDER
    vacuity_s = gate.runs["vacuity"].proc.cpu_s
    if COST_BESIDE_THE_VACUITY_RUN * vacuity_s > _share_s(gate):
        return TOO_EXPENSIVE.format(vacuity_s=vacuity_s)
    looks = looks_in_the_harness(judged.trees[-1].declarations, clang_view(judged.read[-1][1].checked))
    if [look.type for look in looks] != [look.type for look in harness.looks]:
        return OTHER_NUMBERS
    runs = _runs_to_look_for(replayed.runs, MOST_RUNS)
    return _Comparison(gate, judged, harness, looks, runs) if runs else NOTHING_LOOKED_AT


def missing_native_run(gate: CbmcGate, judged: ProgramInputs, replayed: Replayed) -> Diagnostic | None:
    comparison = _comparison(gate, judged, replayed)
    missing = comparison if isinstance(comparison, str) else comparison.missing_runs()
    if isinstance(missing, str):
        gate.details[DETAIL_KEY] = {NOT_COMPARED: missing}
        return None
    gate.details[DETAIL_KEY] = {COMPARED: len(comparison.runs), MISSING: len(missing)}
    return comparison.disagreement(missing[0]) if missing else None
