from __future__ import annotations

import re
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, field, replace
from enum import StrEnum

from leanc.backends.cbmc.argv import approved_bounds, unwind_args, unwindset_args
from leanc.backends.cbmc.output import MESSAGE_TEXT_KEY, PROPERTY_HOLDS, PROPERTY_VIOLATED, CbmcOutput, interpret_output
from leanc.backends.cbmc.symbol_table import without_link_suffix
from leanc.backends.counterexample.properties import is_unwinding_property
from leanc.backends.counterexample.trace import steps_of
from leanc.foundation.cpu_meter import CpuMeter
from leanc.foundation.run_ahead import Command, RunBeside
from leanc.foundation.runner import ProcResult
from leanc.specs.model import VerificationConfig

__all__ = [
    "BoundsSearch",
    "MetLoop",
    "MetLoops",
    "OpenLoop",
    "SearchBeside",
    "SearchEnd",
    "entries_without_effect",
    "is_a_loop",
    "loop_of_property",
    "met_in",
    "met_loops",
    "open_loops",
    "open_loops_below_their_bound",
    "place_of_the_failure",
]

FIRST_LOOK_S, GROWTH_BETWEEN_TWO_LOOKS = 2.5, 2
FREE_SEARCH_S = 2.0
SHARE_OF_THE_RUN = 0.2
FIRST_ROUND_S = 0.3
ROUND_GROWTH = 1.5
LEAST_ROUND_LIMIT_S = 1.0
FIRST_BOUND = 2
ONE_BY_ONE_UP_TO, TWO_BY_TWO_UP_TO = 4, 8
USUAL_ROUNDS, USUAL_DEPTH = 8, 3
SHARE_OF_THE_MEMORY = 4
NEARLY_ALL_ROUNDS = 0.8
UNWINDING_RE = re.compile(
    r"(?P<cut>Not u|U)nwinding (?:loop|recursion) (?P<loop>\S+) iteration (?P<iteration>\d+)(?: file (?P<file>.+) line (?P<line>\d+) function )?"
)
UNWINDING_MESSAGE_RE = re.compile(rb'"messageText": "((?:Not u|U)nwinding [^"]*|size of program expression: [^"]*)"')
UNKNOWN_LOOP_RE = re.compile(r"loop identifier (?P<loop>\S+) .*provided with unwindset")
NO_SUCH_RECURSION = "function identifier {name} provided with unwindset does not match any recursion: CBMC met no call of {name}() inside {name}()"
OTHER_RECURSION = (
    "function identifier {name} provided with unwindset does not match the recursion that CBMC cut at its bound: that is {others}, another function "
    "of this name in the program, and its entry has that name"
)
CUT_AT_THE_BOUND = "Not u"
SYMEX_ENDED = "size of program expression: "
UNWINDING_PROPERTY_RE = re.compile(r"(?P<function>.+?)(?:\.unwind(?P<number>\.\d+)|\.recursion)")
LOOP_NAME_RE = re.compile(r"(?P<function>.+?)(?P<number>\.\d+)?")
HOLDS_WITHOUT_ANY_PROPERTY = "success"


class SearchEnd(StrEnum):
    FOUND = "found"
    NOT_LOWER = "no loop can get a smaller bound"
    NOT_ENOUGH = "a loop needs more than its approved bound"
    NO_ANSWER = "CBMC gave no answer"
    NOT_SHOWN = "the run at these bounds did not show that they are enough"


@dataclass(frozen=True)
class MetLoop:
    place: str = ""
    iteration: int = 0


@dataclass(frozen=True)
class MetLoops:
    cut: Mapping[str, MetLoop]
    unfinished: Mapping[str, MetLoop] = field(default_factory=dict)
    end_by_themselves: frozenset[str] = frozenset()


@dataclass(frozen=True)
class OpenLoop:
    property_id: str
    suspects: tuple[str, ...]
    is_violated: bool

    def __str__(self) -> str:
        return " or ".join(self.suspects)


def met_loops(texts: Iterable[str]) -> MetLoops:
    cut, unwound, has_ended = {}, {}, False
    for text in texts:
        has_ended = has_ended or text.startswith(SYMEX_ENDED)
        if found := UNWINDING_RE.match(text):
            met = MetLoop(f"{found['file']}:{found['line']}" if found["file"] else "", int(found["iteration"]))
            loops = cut if found["cut"] == CUT_AT_THE_BOUND else unwound
            loops[found["loop"]] = max(met, loops.get(found["loop"], met), key=lambda loop: loop.iteration)
    others = {loop: met for loop, met in unwound.items() if loop not in cut}
    return MetLoops(cut, end_by_themselves=frozenset(others)) if has_ended else MetLoops(cut, others)


def _rounds_in(texts: Iterable[str]) -> int:
    return sum(UNWINDING_RE.match(text) is not None for text in texts)


def _message_texts(output: CbmcOutput) -> Iterable[str]:
    return (str(message.get(MESSAGE_TEXT_KEY, "")) for message in output.messages)


def met_in(output: CbmcOutput) -> MetLoops:
    return met_loops(_message_texts(output))


def loop_of_property(property_id: str) -> str:
    found = UNWINDING_PROPERTY_RE.fullmatch(property_id)
    return f"{found['function']}{found['number'] or ''}" if found else ""


def _as_written(loop: str) -> str:
    named = LOOP_NAME_RE.fullmatch(loop)
    return f"{without_link_suffix(named['function'])}{named['number'] or ''}" if named else loop


def _unwinding_results(output: CbmcOutput) -> list[dict]:
    return [result for result in output.results or [] if is_unwinding_property(result)]


def _cut_recursions(output: CbmcOutput) -> set[str]:
    return {loop for result in _unwinding_results(output) if (loop := loop_of_property(str(result.get("property")))) and not is_a_loop(loop)}


def _cut_loops(output: CbmcOutput) -> dict[str, MetLoop]:
    return {loop: met for loop, met in met_in(output).cut.items() if is_a_loop(loop)} | dict.fromkeys(_cut_recursions(output), MetLoop())


def place_of_the_failure(result: dict) -> dict:
    failed = [step for step in steps_of(result.get("trace")) if step.get("stepType") == "failure" and step.get("property") == result.get("property")]
    return next((step["sourceLocation"] for step in failed if isinstance(step.get("sourceLocation"), dict)), {})


def open_loops(output: CbmcOutput) -> list[OpenLoop]:
    not_shown = [result for result in _unwinding_results(output) if result.get("status") != PROPERTY_HOLDS]
    cut, found = _cut_loops(output) if not_shown else {}, []
    for result in not_shown:
        property_id, place = str(result.get("property")), place_of_the_failure(result)
        name = loop_of_property(property_id)
        of_the_name = {loop: met.place for loop, met in cut.items() if _as_written(loop) == name} if is_a_loop(name) else {}
        there = [loop for loop, where in of_the_name.items() if where == f"{place.get('file')}:{place.get('line')}"]
        found.append(OpenLoop(property_id, tuple(sorted(there or of_the_name or [name])), result.get("status") == PROPERTY_VIOLATED))
    return found


def open_loops_below_their_bound(output: CbmcOutput, smaller: Collection[str]) -> list[OpenLoop]:
    return [found for found in open_loops(output) if any(loop in smaller for loop in found.suspects)]


def entries_without_effect(output: CbmcOutput, unwindset: Collection[str]) -> list[str]:
    texts = [*_message_texts(output)]
    met = {found["loop"] for text in texts if (found := UNWINDING_RE.match(text)) and not is_a_loop(found["loop"])}
    reported = [text for text in texts if (found := UNKNOWN_LOOP_RE.match(text)) and found["loop"] in unwindset]
    for name in sorted(name for name in unwindset if not is_a_loop(name)):
        cut = {recursion for recursion in _cut_recursions(output) if _as_written(recursion) == _as_written(name)}
        if _as_written(name) not in met:
            reported.append(NO_SUCH_RECURSION.format(name=name))
        elif cut and name not in cut:
            reported.append(OTHER_RECURSION.format(name=name, others=", ".join(sorted(cut))))
    return reported


def is_a_loop(name: str) -> bool:
    return "." in name


def _larger(bound: int) -> int:
    if bound < ONE_BY_ONE_UP_TO:
        return bound + 1
    return bound + 2 if bound < TWO_BY_TWO_UP_TO else 2 * bound


@dataclass
class BoundsSearch:
    command: Command
    verification: VerificationConfig
    tried: dict[str, int] = field(default_factory=dict)
    rounds: list[ProcResult] = field(default_factory=list)
    end: SearchEnd | None = None
    needs_more: tuple[str, ...] = ()
    too_small: dict[str, int] = field(default_factory=dict)
    next_round_s: float = FIRST_ROUND_S
    end_by_themselves: frozenset[str] = frozenset()
    keeps_others_small: bool = False
    recursions: frozenset[str] = frozenset()
    cut_loops: int = 0
    unrolled_rounds: int = 0

    def approved(self, loop: str) -> int:
        return approved_bounds(self.verification).get(loop, self.verification.unwind)

    def _lower(self, bounds: Mapping[str, int]) -> dict[str, int]:
        return {loop: bound for loop, bound in bounds.items() if bound < self.approved(loop)}

    @property
    def smaller(self) -> dict[str, int]:
        return self._lower(self.tried) if self.end in (SearchEnd.FOUND, SearchEnd.NOT_ENOUGH) else {}

    @property
    def with_usual_rounds(self) -> dict[str, int]:
        return self._lower({loop: max(bound, USUAL_ROUNDS + 1 if is_a_loop(loop) else USUAL_DEPTH) for loop, bound in self.tried.items()})

    @property
    def with_few_rounds(self) -> dict[str, int]:
        few = {loop: TWO_BY_TWO_UP_TO for loop in self.needs_more if TWO_BY_TWO_UP_TO < self.approved(loop)}
        return {**self.smaller, **few} if few else {}

    def saves_little(self, texts_of_the_run: Collection[str]) -> bool:
        lowers_few = self.end is SearchEnd.FOUND and 2 * len(self.smaller) < self.cut_loops
        has_unrolled = any(text.startswith(SYMEX_ENDED) for text in texts_of_the_run)
        return lowers_few and has_unrolled and self.unrolled_rounds > NEARLY_ALL_ROUNDS * _rounds_in(texts_of_the_run)

    @property
    def is_answering(self) -> bool:
        return self.end is None and bool(self.rounds) and not self.keeps_others_small

    def detail(self) -> dict[str, object]:
        return {"end": self.end.value if self.end is not None else None, "tried": dict(self.tried), "too_small": dict(self.too_small)}

    def start(self, met: MetLoops) -> bool:
        self.end_by_themselves = met.end_by_themselves
        self.tried = {loop: self._first(loop) for loop in (*met.cut, *met.unfinished)}
        return bool(self.tried)

    def _first(self, loop: str) -> int:
        return min(FIRST_BOUND, self.approved(loop))

    def _bounds_of_a_round(self) -> list[str]:
        if not self.keeps_others_small:
            return unwind_args(self.verification, self.tried)
        others = {loop: self._first(loop) for loop in approved_bounds(self.verification)}
        with_a_symbol = {loop: bound for loop, bound in self.tried.items() if is_a_loop(loop) or loop in self.recursions}
        bounds = others | {loop: self.approved(loop) for loop in self.end_by_themselves} | with_a_symbol
        return unwindset_args(min(FIRST_BOUND, self.verification.unwind), bounds)

    def _at_the_tried_bounds(self, limit_s: float) -> Command:
        argv, approved = self.command.argv, unwind_args(self.verification)
        start = argv.index(approved[0])
        tried = (*argv[:start], *self._bounds_of_a_round(), *argv[start + len(approved) :])
        return replace(self.command, argv=tried, limits=replace(self.command.limits, timeout_s=max(LEAST_ROUND_LIMIT_S, limit_s)))

    def one_round(self, run: Callable[[Command], ProcResult], limit_s: float) -> float:
        proc = run(self._at_the_tried_bounds(limit_s))
        self.rounds.append(replace(proc, stdout=""))
        self.next_round_s = ROUND_GROWTH * proc.cpu_s
        output = interpret_output(proc.stdout)
        is_answered = not output.parse_error and (output.results is not None or output.cprover_status == HOLDS_WITHOUT_ANY_PROPERTY)
        if is_answered and not proc.timed_out:
            self._read(output)
        elif not self.keeps_others_small:
            self.keeps_others_small, self.next_round_s = True, FIRST_ROUND_S
        elif not proc.timed_out:
            self.end = SearchEnd.NO_ANSWER
        return proc.cpu_s

    def _read(self, output: CbmcOutput) -> None:
        still_open, cut = open_loops(output), _cut_loops(output)
        self.cut_loops, self.unrolled_rounds = len(cut), _rounds_in(_message_texts(output))
        self.recursions |= {loop for loop in cut if not is_a_loop(loop)}
        new = cut.keys() - self.tried.keys()
        ran_longer = new & self.end_by_themselves if self.keeps_others_small else new
        self.tried = {loop: self._first(loop) for loop in cut} | self.tried
        at_their_bounds = [found for found in still_open if all(self._is_at_its_bound(loop) for loop in found.suspects)]
        larger = {loop for found in still_open for loop in found.suspects if loop in self.tried and not self._is_at_its_bound(loop)}
        certain = {found.suspects[0] for found in still_open if found.is_violated and len(found.suspects) == 1}
        self.too_small |= {loop: self.tried[loop] for loop in sorted(certain & self.tried.keys())}
        if larger or ran_longer:
            self.tried |= {loop: min(self.approved(loop), _larger(self.tried[loop])) for loop in larger}
        elif at_their_bounds:
            self.needs_more = next((found.suspects for found in at_their_bounds if found.is_violated), ())
            self.end = SearchEnd.NOT_ENOUGH if self.needs_more else SearchEnd.NO_ANSWER
        elif still_open:
            self.end = SearchEnd.NO_ANSWER
        else:
            self.tried = {loop: self.tried[loop] for loop in sorted(cut)}
            lower = {loop: bound for loop, bound in self.tried.items() if bound < self.approved(loop)}
            self.tried, self.end = (lower, SearchEnd.FOUND) if lower else (self.tried, SearchEnd.NOT_LOWER)

    def for_another_text(self) -> BoundsSearch:
        if self.end is not SearchEnd.NOT_ENOUGH:
            return self
        too_small = {loop: bound for loop, bound in self.too_small.items() if loop in self.smaller}
        return replace(self, end=None, tried=self.smaller, needs_more=(), too_small=too_small, rounds=[])

    def after_a_run_at_its_bounds(self, output: CbmcOutput) -> BoundsSearch:
        goes_on = replace(self, end=None, tried=dict(self.tried), needs_more=(), too_small=dict(self.too_small))
        goes_on._read(output)
        return goes_on

    def _is_at_its_bound(self, loop: str) -> bool:
        return loop in self.tried and self.tried[loop] >= self.approved(loop)


def _unwinding_texts(output: bytearray) -> list[str]:
    return [text.decode("utf-8", "replace") for text in UNWINDING_MESSAGE_RE.findall(output)]


@dataclass
class _Look:
    run: Callable[[Command, CpuMeter], ProcResult]
    told: BoundsSearch
    next_look_s: float
    ends_the_run: bool = False
    used_s: float = 0.0

    def __call__(self, output: bytearray, cpu: CpuMeter) -> bool:
        search = self.told
        if search.end is not None or cpu.sampled_s < self.next_look_s:
            return False
        if not search.tried and not search.start(met_loops(_unwinding_texts(output))):
            self.next_look_s = GROWTH_BETWEEN_TWO_LOOKS * cpu.sampled_s
            return False
        while search.end is None and search.next_round_s <= (left_s := FREE_SEARCH_S + SHARE_OF_THE_RUN * cpu.sampled_s - self.used_s):
            self.used_s += search.one_round(lambda command: self.run(command, cpu), left_s)
        self.ends_the_run = bool(search.smaller) and not search.saves_little(_unwinding_texts(output))
        return self.ends_the_run


@dataclass(frozen=True)
class SearchBeside:
    command: Command
    verification: VerificationConfig
    earlier: BoundsSearch | None = None

    def search(self) -> BoundsSearch:
        limits = self.command.limits
        command = replace(self.command, limits=replace(limits, memory_mb=limits.memory_mb and limits.memory_mb // SHARE_OF_THE_MEMORY))
        if self.earlier is None:
            return BoundsSearch(command, self.verification)
        known = {"tried": dict(self.earlier.tried), "too_small": dict(self.earlier.too_small)}
        return replace(self.earlier, command=command, rounds=[], next_round_s=FIRST_ROUND_S, **known)

    def begin(self, run: RunBeside) -> _Look:
        return _Look(run, self.search(), FIRST_LOOK_S)
