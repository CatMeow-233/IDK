from __future__ import annotations

import re
import struct
from collections import defaultdict
from collections.abc import Collection, Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from itertools import combinations, groupby

from leanc.backends.cbmc.argv import JSON_OUTPUT, build_cbmc_argv
from leanc.backends.cbmc.execution import STAGE, TOOL, auxiliary_run_problem, snapshot_cwd
from leanc.backends.cbmc.gate_state import CbmcGate
from leanc.backends.cbmc.native_replay import EndedElsewhere, Replayed
from leanc.backends.cbmc.output import PROPERTY_HOLDS, PROPERTY_VIOLATED
from leanc.backends.cbmc.program_inputs import ProgramInputs, with_looks_in_the_harness
from leanc.backends.cbmc.replay_harness import ReplayHarness
from leanc.backends.cbmc.replay_request import NativeRun
from leanc.foundation.models import Diagnostic, Location
from leanc.rules.byte_flows import numbers_show_other_bytes
from leanc.rules.clang_tree import INTEGERS, RefusedCode
from leanc.rules.enum_operands import clang_view
from leanc.rules.harness_looks import (
    FLOAT_INPUT, FLOATS, INPUT, LOOK_DECLARATIONS, LOOKED_AT, LOOKED_AT_FLOAT, Look, input_noted, looks_in_the_harness,
)
from leanc.rules.inserted_checks import INSERTED_PREFIX

__all__ = ["DETAIL_KEY", "MISSING", "NOT_COMPARED", "NOT_FIXED", "RULE_ID", "missing_native_run"]

DETAIL_KEY = "native_paths"
RULE_ID = "native-path"
LOG_NAME = "native paths"
MOST_RUNS, PAIRED_NUMBERS = 16, 8
MAX_LISTED_VALUES = 6
LEAST_TIMEOUT_S = 3.0
LEAST_SHARE_S, SHARE, OTHER_TOOLS_S = 0.5, 0.25, 3.5
COST_BESIDE_THE_VACUITY_RUN = 1.3
COMPARED, MISSING, NOT_COMPARED, NOT_FIXED = "compared", "missing", "not_compared", "not_fixed"
ADDRESSES = range(5 << 44, 8 << 44)
POINTER_BITS = 64
ELEMENT_RE = re.compile(r"(?P<array>.+)\[(?P<at>[0-9]+)\]")
NOT_A_NUMBER = 0x7FF8000000000000
WORD = 1 << 64
ENTRY_POINT_OPTION = "--function"
ANY_INPUT = f"__VERIFIER_nondet_{INSERTED_PREFIX}"
RUN, TIMES, SEEN, ALL, MOST, NUMBERS, IS_CUT, IS_THE_SAME, NUMBER, RUNS_THE_HARNESS, CALLS_MAIN = (
    f"{INSERTED_PREFIX}{name}"
    for name in ("run", "times", "seen", "all", "most", "numbers", "is_cut", "is_the_same", "number", "runs_the_harness", "calls_main")
)
ARGUMENTS_OF_MAIN = ("1", "0", "0")
ANSWER = r"^\[{function}\.assertion\.(?P<number>[0-9]+)\] .*: (?P<status>{holds}|{violated})$"
FLOAT_AS_BITS = f"""static long long {INSERTED_PREFIX}bits(double value)
{{
__CPROVER_HIDE:;
    union {{ double number; long long bits; }} seen;
    seen.number = value;
    return value != value ? {NOT_A_NUMBER}ll : value == 0 ? 0 : seen.bits;
}}
"""
NOT_REPLAYED = "the harness was not replayed"
NO_ANSWER = f"CBMC ({LOG_NAME} run) gave no answer for every run"
CALLS_IN_ANOTHER_ORDER = "the harness calls functions on both sides of an assignment, whose order CBMC and clang choose differently"
OTHER_NUMBERS = "clang and CBMC read different numbers in the harness"
OVER_A_LIMIT = "the vacuity run reached a limit, and the comparison takes about as long"
TOO_EXPENSIVE = (
    "the comparison takes about as long as the vacuity run ({vacuity_s:.1f} s), more than a quarter of the CPU time of the other runs of this gate"
)
NOTHING_LOOKED_AT = (
    "no run of the compiled program to the end of the harness has a number to compare: a variable of the harness at a LEANC_REACH, or a number "
    "in an assertion"
)
NOTHING_FIXED = (
    "the compiled program itself gives every such number, or the way through the harness, otherwise when its memory lies elsewhere or its "
    "unset bytes are others"
)
DISAGREE = "CBMC and the compiled program disagree: with {inputs} the compiled program runs to the end of the harness, and "
MISSING_NUMBER = (
    "`{code}` is {value} at {place}; CBMC has no run with this input and this value, so its answer does not cover this program"
)
OTHER_END = (
    "`{code}` is {value} at {place}, the last number that Lean C compares there; CBMC has no run with this input that comes to the end with "
    "the same numbers, so its answer does not cover this program"
)


def _literal(value: int) -> str:
    signed = value % WORD - (WORD if value % WORD >= WORD // 2 else 0)
    return f"{signed}ll" if signed > -WORD // 2 else f"({signed + 1}ll - 1)"


def _table(kind: str, name: str, rows: Iterable[Iterable[int]]) -> str:
    filled = ["{" + ", ".join(map(_literal, row)) + "}" for row in rows]
    return f"static const {kind} {name}[][{filled[0].count(',') + 1}] = {{{', '.join(filled)}}};\n"


def _by_place(run: NativeRun, looks: int) -> dict[int, list[int]]:
    found: dict[int, list[int]] = defaultdict(list)
    for place, value in (*run.looks, *((looks + function, value) for function, value in run.inputs)):
        found[place].append(value)
    return found


def _numbers_at(place: int, numbers: Sequence[dict[int, list[int]]], any_more: str) -> tuple[str, str]:
    turns = [len(run[place]) for run in numbers]
    rows = ([*run[place], *[0] * (max(turns) - len(run[place]))] for run in numbers)
    has_one = f"at < {turns[0]}" if len(set(turns)) == 1 else f"(at < {min(turns)} || at < {MOST}[place][{RUN}])"
    choice = f"case {place}: return {has_one} ? {NUMBERS}{place}[{RUN}][at] == value : {any_more};"
    return _table("long long", f"{NUMBERS}{place}", rows), choice


def _definitions(
    runs: Sequence[NativeRun], looks: int, functions: int, asks_at_each_look: bool = False, not_fixed: Collection[int] = ()
) -> str:
    numbers = [_by_place(run, looks) for run in runs]
    places = range(looks + functions + 1)
    any_more = f"{IS_CUT}[{RUN}][0]" if any(run.is_cut for run in runs) else "0"
    asked = [place for place in places if place not in not_fixed and any(run[place] for run in numbers)]
    tables, choices = zip(*(_numbers_at(place, numbers, any_more) for place in asked))
    choices += tuple(f"case {place}: return 1;" for place in sorted(not_fixed))
    after_a_look = [f'__CPROVER_assert({SEEN}[0] != {number + 1}, "look");' for number in range(len(runs[0].looks))] if asks_at_each_look else []
    at_the_end = [f'__CPROVER_assert({RUN} != {number}, "native run");' for number in range(len(runs))]
    return f"""extern unsigned {RUN};
static unsigned {TIMES}[{len(places)}], {SEEN}[2];
{_table("unsigned", MOST, ([len(run[place]) for run in numbers] for place in places))}\
{"".join(tables)}{_table("unsigned", ALL, ([len(run.looks), len(run.inputs)] for run in runs))}\
{_table("_Bool", IS_CUT, ([run.is_cut] for run in runs))}{FLOAT_AS_BITS}
static _Bool {IS_THE_SAME}(unsigned place, unsigned at, long long value)
{{
__CPROVER_HIDE:;
    switch (place) {{ {" ".join(choices)} default: return {any_more}; }}
}}
static void {NUMBER}(unsigned place, long long value)
{{
__CPROVER_HIDE:;
    __CPROVER_assume({IS_THE_SAME}(place, {TIMES}[place]++, value));
}}
void {INPUT}(unsigned function, long long value)
{{
__CPROVER_HIDE:;
    {NUMBER}({looks} + function, value);
    {SEEN}[1]++;
}}
void {FLOAT_INPUT}(unsigned function, double value)
{{
__CPROVER_HIDE:;
    {INPUT}(function, {INSERTED_PREFIX}bits(value));
}}
long long {LOOKED_AT}(unsigned place, long long value)
{{
__CPROVER_HIDE:;
    {NUMBER}(place, value);
    {SEEN}[0]++;
    {" ".join(after_a_look)}
    return value;
}}
double {LOOKED_AT_FLOAT}(unsigned place, double value)
{{
__CPROVER_HIDE:;
    {LOOKED_AT}(place, {INSERTED_PREFIX}bits(value));
    return value;
}}
void {CALLS_MAIN}(void);
void {RUNS_THE_HARNESS}(void)
{{
__CPROVER_HIDE:;
    __CPROVER_assume({RUN} < {len(runs)});
    {CALLS_MAIN}();
    __CPROVER_assume({SEEN}[0] >= {ALL}[{RUN}][0] && {SEEN}[1] >= {ALL}[{RUN}][1]);
    {" ".join(at_the_end)}
}}
"""


def _behind_the_harness(harness: ReplayHarness) -> str:
    arguments = ", ".join(ARGUMENTS_OF_MAIN[: harness.parameters_of_main])
    return f"\nvoid {CALLS_MAIN}(void) {{ __CPROVER_HIDE:; main({arguments}); }}\n" + "".join(
        f"__typeof__({name}()) {ANY_INPUT}{number}(void); __typeof__({name}()) {name}(void) {{ __typeof__({name}()) value = {ANY_INPUT}{number}(); "
        f"{input_noted(number, harness.input_types[number])}return value; }}\n"
        for name, number in harness.sites.functions.items()
        if number in harness.input_types
    )


def _kinds_of_numbers(run: NativeRun) -> set[tuple]:
    inputs = [(True, at, value) for at, (_, value) in enumerate(run.inputs)]
    looks = [(False, place, value) for place, value in run.looks]
    kinds = [(is_input, at, value if value < 2 else 1 + value.bit_length()) for is_input, at, value in (*inputs, *looks)]
    return {*kinds, *combinations((*kinds[: min(len(inputs), PAIRED_NUMBERS)], *kinds[len(inputs) :][:PAIRED_NUMBERS]), 2)}


def _way_through(run: NativeRun) -> tuple[int, ...]:
    return tuple(place for place, _ in run.looks)


def _eight_bytes_around(look: Look) -> tuple | None:
    element = ELEMENT_RE.fullmatch(look.code) if look.is_beside and look.type in INTEGERS else None
    if element is None:
        return None
    bits = INTEGERS[look.type].bits
    return look.begin, element["array"], int(element["at"]) * bits // POINTER_BITS, bits


def _addresses_in_smaller_numbers(looks: Sequence[Look], run: NativeRun) -> Iterator[set[int]]:
    for eight_bytes, found in groupby(run.looks, lambda seen: _eight_bytes_around(looks[seen[0]])):
        if eight_bytes is None:
            continue
        *_, bits = eight_bytes
        numbers, together = list(found), POINTER_BITS // bits
        for parts in (numbers[first : first + together] for first in range(0, len(numbers), together)):
            if sum(value % (1 << bits) << bits * at for at, (_, value) in enumerate(parts)) in ADDRESSES:
                yield {place for place, _ in parts}


def _numbers_that_change(looks: Sequence[Look], runs: Sequence[NativeRun], ended: Sequence[EndedElsewhere]) -> frozenset[int]:
    pairs = (pair for run in runs for found in ended if run.taken in found for pair in zip(run.looks, found[run.taken].looks, strict=True))
    changed = {place for (place, value), (_, other) in pairs if value != other}
    addresses = (places for run in runs for places in _addresses_in_smaller_numbers(looks, run))
    return frozenset(changed.union(*(places for places in addresses if not changed.isdisjoint(places))))


def _goes_the_same_way(run: NativeRun, ended: Sequence[EndedElsewhere]) -> bool:
    others = (found[run.taken] for found in ended if run.taken in found)
    return all(other is not None and _way_through(other) == _way_through(run) for other in others)


def _runs_to_look_for(runs: Sequence[NativeRun], most: int) -> list[NativeRun]:
    different = {(run.inputs, run.looks): run for run in reversed(runs)}.values()
    left = [(run, _way_through(run), _kinds_of_numbers(run)) for run in reversed(different)]
    chosen: list[NativeRun] = []
    known: set[tuple] = set()

    def is_worth(found: tuple[NativeRun, tuple, set[tuple]]) -> tuple[bool, bool, int]:
        run, way, kinds = found
        return run.inputs not in known, way not in known, len(kinds - known)

    while left and len(chosen) < most:
        own = [found for found in left if not found[0].is_copy] if len(chosen) < most // 2 else []
        run, way, kinds = best = max(own or left, key=is_worth)
        left.remove(best)
        chosen.append(run)
        known |= {run.inputs, way, *kinds}
    return chosen


@dataclass(frozen=True)
class _Comparison:
    gate: CbmcGate
    judged: ProgramInputs
    harness: ReplayHarness
    looks: Sequence[Look]
    runs: Sequence[NativeRun]
    not_fixed: frozenset[int] = frozenset()

    def reached(self, runs: Sequence[NativeRun], assertions: int, *, asks_at_each_look: bool = False) -> list[bool] | str:
        ctx = self.gate.ctx
        limits = replace(self.gate.limits, timeout_s=min(self.gate.limits.timeout_s, max(LEAST_TIMEOUT_S, _share_s(self.gate))))
        wraps = tuple(look.wrap(number) for number, look in enumerate(self.looks))
        definitions = _definitions(runs, len(self.looks), len(self.harness.sites.functions), asks_at_each_look, self.not_fixed)
        try:
            texts = with_looks_in_the_harness(ctx, self.judged, wraps, f"{LOOK_DECLARATIONS}\n", _behind_the_harness(self.harness), definitions)
        except RefusedCode as crossing:
            return str(crossing)
        function = LOOKED_AT if asks_at_each_look else RUNS_THE_HARNESS
        selected = [f"{function}.assertion.{number + 1}" for number in range(assertions)]
        argv = build_cbmc_argv(ctx, mode="vacuity", inputs=texts, selected=selected, smaller=self.judged.smaller_bounds)
        argv.remove(JSON_OUTPUT)
        proc = ctx.run([*argv, ENTRY_POINT_OPTION, RUNS_THE_HARNESS], limits=limits, cwd=snapshot_cwd(ctx))
        self.gate.invocations.append(proc.to_invocation(TOOL, ctx.run_dir, ctx.log_name(STAGE, LOG_NAME)))
        answer = re.compile(ANSWER.format(function=function, holds=PROPERTY_HOLDS, violated=PROPERTY_VIOLATED), re.M)
        answers = {int(found["number"]): found["status"] == PROPERTY_VIOLATED for found in answer.finditer(proc.stdout)}
        if answers.keys() != set(range(1, assertions + 1)):
            problem = auxiliary_run_problem(f"CBMC ({LOG_NAME} run)", proc, limits)
            return problem.summary if problem and not answers else NO_ANSWER
        return [answers[number] for number in sorted(answers)]

    def missing_runs(self) -> list[NativeRun] | str:
        reached = self.reached(self.runs, len(self.runs))
        return reached if isinstance(reached, str) else [run for run, is_reached in zip(self.runs, reached, strict=True) if not is_reached]

    def of_what_is_fixed(self, missing: Sequence[NativeRun], ended: Sequence[EndedElsewhere]) -> _Comparison:
        same_way = [run for run in missing if _goes_the_same_way(run, ended)]
        not_fixed = _numbers_that_change(self.looks, same_way, ended)
        left = tuple(run for run in same_way if not not_fixed.issuperset(_way_through(run)))
        return replace(self, runs=left, not_fixed=not_fixed)

    def names_of_what_is_not_fixed(self) -> list[str]:
        found = (self.looks[place] for place in sorted(self.not_fixed))
        return list(dict.fromkeys(f"`{look.code}` at {look.file}:{look.line}" for look in found))

    def disagreement(self, run: NativeRun) -> Diagnostic:
        names = {number: name for name, number in self.harness.sites.functions.items()}
        inputs = [f"{names[number]}()={_shown(value, self.harness.input_types[number])}" for number, value in run.inputs]
        reached = self.reached([run], len(run.looks), asks_at_each_look=True)
        lacking = [] if isinstance(reached, str) else [look for look, is_reached in zip(run.looks, reached, strict=True) if not is_reached]
        place, value = lacking[0] if lacking else [look for look in run.looks if look[0] not in self.not_fixed][-1]
        look = self.looks[place]
        location = Location(file=look.file, line=look.line)
        text = DISAGREE + (MISSING_NUMBER if lacking else OTHER_END)
        message = text.format(inputs=_listed(inputs), code=look.code, value=_shown(value, look.type), place=location.short())
        return Diagnostic(tool=TOOL, rule_id=RULE_ID, severity="error", message=message, location=location)


def _share_s(gate: CbmcGate) -> float:
    return max(LEAST_SHARE_S, SHARE * (OTHER_TOOLS_S + gate.used_s))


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
    if "sliced" in gate.runs:
        return OVER_A_LIMIT
    vacuity_s = gate.runs["vacuity"].proc.cpu_s
    if COST_BESIDE_THE_VACUITY_RUN * vacuity_s > _share_s(gate):
        return TOO_EXPENSIVE.format(vacuity_s=vacuity_s)
    looks = looks_in_the_harness(judged.trees[-1].declarations, clang_view(judged.read[-1][1].checked), harness.types)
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
    if not missing:
        return None
    ended = replayed.elsewhere(missing) if numbers_show_other_bytes(judged.trees) else []
    if isinstance(ended, Diagnostic):
        return ended
    found = len(comparison.runs) - len(missing)
    comparison = comparison.of_what_is_fixed(missing, ended)
    missing = comparison.missing_runs() if comparison.not_fixed and comparison.runs else comparison.runs
    if isinstance(missing, str) or not found + len(comparison.runs):
        gate.details[DETAIL_KEY] = {NOT_COMPARED: missing or NOTHING_FIXED}
        return None
    names = {NOT_FIXED: comparison.names_of_what_is_not_fixed()} if comparison.not_fixed else {}
    gate.details[DETAIL_KEY] = {COMPARED: found + len(comparison.runs), MISSING: len(missing), **names}
    return comparison.disagreement(missing[0]) if missing else None
