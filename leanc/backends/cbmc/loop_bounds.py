from __future__ import annotations

import re
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, field, replace
from enum import StrEnum

from leanc.backends.cbmc.argv import approved_bounds, unwind_args, unwindset_args
from leanc.backends.cbmc.output import MESSAGE_TEXT_KEY, PROPERTY_HOLDS, CbmcOutput, interpret_output
from leanc.backends.cbmc.symbol_table import without_link_suffix
from leanc.backends.counterexample.properties import is_unwinding_property
from leanc.foundation.cpu_meter import CpuMeter
from leanc.foundation.run_ahead import Command, RunBeside
from leanc.foundation.runner import ProcResult
from leanc.specs.model import VerificationConfig

__all__ = ["BoundsSearch", "MetLoops", "SearchBeside", "SearchEnd", "entries_without_effect", "is_a_loop", "loop_of_property", "loops_not_shown_to_end", "message_texts", "met_loops"]

FIRST_LOOK_S = 2.5
FREE_SEARCH_S = 2.0
SHARE_OF_THE_RUN = 0.2
FIRST_ROUND_S = 0.3
ROUND_GROWTH = 1.5
LEAST_ROUND_LIMIT_S = 1.0
FIRST_BOUND = 2
ONE_BY_ONE_UP_TO, TWO_BY_TWO_UP_TO = 4, 8
SHARE_OF_THE_MEMORY = 4
UNWINDING_RE = re.compile(
    r"(?P<cut>Not u|U)nwinding (?:loop|recursion) (?P<loop>\S+) iteration \d+(?: file (?P<file>.+) line (?P<line>\d+) function )?"
)
UNWINDING_MESSAGE_RE = re.compile(rb'"messageText": "((?:Not u|U)nwinding [^"]*|size of program expression: [^"]*)"')
UNKNOWN_LOOP_RE = re.compile(r"loop identifier (?P<loop>\S+) .*provided with unwindset")
NO_SUCH_RECURSION = "function identifier {name} provided with unwindset does not match any recursion: CBMC met no call of {name}() inside {name}()"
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


@dataclass(frozen=True)
class MetLoops:
    cut: Mapping[str, str]
    end_by_themselves: frozenset[str] = frozenset()


def met_loops(texts: Iterable[str]) -> MetLoops:
    cut, seen, has_ended = {}, {}, False
    for text in texts:
        has_ended = has_ended or text.startswith(SYMEX_ENDED)
        if found := UNWINDING_RE.match(text):
            place = f"{found['file']}:{found['line']}" if found["file"] else ""
            seen[found["loop"]] = place
            if found["cut"] == CUT_AT_THE_BOUND:
                cut[found["loop"]] = place
    return MetLoops(cut, frozenset(seen.keys() - cut.keys())) if has_ended else MetLoops(seen)


def message_texts(output: CbmcOutput) -> Iterable[str]:
    return (str(message.get(MESSAGE_TEXT_KEY, "")) for message in output.messages)


def loop_of_property(property_id: str) -> str:
    found = UNWINDING_PROPERTY_RE.fullmatch(property_id)
    return f"{without_link_suffix(found['function'])}{found['number'] or ''}" if found else ""


def _as_written(loop: str) -> str:
    named = LOOP_NAME_RE.fullmatch(loop)
    return f"{without_link_suffix(named['function'])}{named['number'] or ''}" if named else loop


def entries_without_effect(output: CbmcOutput, unwindset: Collection[str]) -> list[str]:
    texts = [*message_texts(output)]
    recursions = {found["loop"] for text in texts if (found := UNWINDING_RE.match(text)) and not is_a_loop(found["loop"])}
    reported = [text for text in texts if (found := UNKNOWN_LOOP_RE.match(text)) and found["loop"] in unwindset]
    never_met = [name for name in sorted(unwindset) if not is_a_loop(name) and without_link_suffix(name) not in recursions]
    return reported + [NO_SUCH_RECURSION.format(name=name) for name in never_met]


def is_a_loop(name: str) -> bool:
    return "." in name


def loops_not_shown_to_end(results: Iterable[dict]) -> list[str]:
    return [loop_of_property(str(result.get("property"))) for result in results if is_unwinding_property(result) and result.get("status") != PROPERTY_HOLDS]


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
    needs_more: str = ""
    too_small: dict[str, int] = field(default_factory=dict)
    next_round_s: float = FIRST_ROUND_S
    end_by_themselves: frozenset[str] = frozenset()
    keeps_others_small: bool = False

    def approved(self, loop: str) -> int:
        return approved_bounds(self.verification).get(loop, self.verification.unwind)

    def detail(self) -> dict[str, object]:
        return {"end": self.end.value if self.end is not None else None, "tried": dict(self.tried), "too_small": dict(self.too_small)}

    def start(self, met: MetLoops) -> bool:
        self.end_by_themselves = met.end_by_themselves
        self.tried = {loop: self._first(loop) for loop in met.cut}
        return bool(self.tried)

    def _first(self, loop: str) -> int:
        return min(FIRST_BOUND, self.approved(loop))

    def _bounds_of_a_round(self) -> list[str]:
        if not self.keeps_others_small:
            return unwind_args(self.verification, self.tried)
        others = {loop: self._first(loop) for loop in approved_bounds(self.verification)}
        bounds = others | {loop: self.approved(loop) for loop in self.end_by_themselves} | self.tried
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
        is_open, cut = loops_not_shown_to_end(output.results or []), met_loops(message_texts(output)).cut
        new = cut.keys() - self.tried.keys()
        ran_longer = new & self.end_by_themselves if self.keeps_others_small else new
        self.tried = {loop: self._first(loop) for loop in cut} | self.tried
        not_shown = {loop for loop in self.tried if _as_written(loop) in is_open}
        self.too_small |= {loop: self.tried[loop] for loop in not_shown}
        self.needs_more = next((loop for loop in sorted(not_shown) if self.tried[loop] >= self.approved(loop)), "")
        if self.needs_more:
            self.end = SearchEnd.NOT_ENOUGH
        elif not_shown or ran_longer:
            self.tried |= {loop: min(self.approved(loop), _larger(self.tried[loop])) for loop in not_shown}
        elif is_open:
            self.end = SearchEnd.NO_ANSWER
        else:
            self.tried = {loop: self.tried[loop] for loop in sorted(cut)}
            lower = {loop: bound for loop, bound in self.tried.items() if bound < self.approved(loop)}
            self.tried, self.end = (lower, SearchEnd.FOUND) if lower else (self.tried, SearchEnd.NOT_LOWER)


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
        if not search.tried and not search.start(met_loops(text.decode("utf-8", "replace") for text in UNWINDING_MESSAGE_RE.findall(output))):
            self.next_look_s = 2 * cpu.sampled_s
            return False
        while search.end is None and search.next_round_s <= (left_s := FREE_SEARCH_S + SHARE_OF_THE_RUN * cpu.sampled_s - self.used_s):
            self.used_s += search.one_round(lambda command: self.run(command, cpu), left_s)
        self.ends_the_run = search.end is SearchEnd.FOUND
        return self.ends_the_run


@dataclass(frozen=True)
class SearchBeside:
    command: Command
    verification: VerificationConfig
    tried: Mapping[str, int] = field(default_factory=dict)
    end_by_themselves: frozenset[str] = frozenset()

    def search(self) -> BoundsSearch:
        limits = self.command.limits
        smaller = replace(limits, memory_mb=limits.memory_mb and limits.memory_mb // SHARE_OF_THE_MEMORY)
        return BoundsSearch(
            replace(self.command, limits=smaller), self.verification, dict(self.tried), end_by_themselves=self.end_by_themselves
        )

    def begin(self, run: RunBeside) -> _Look:
        return _Look(run, self.search(), FIRST_LOOK_S)
