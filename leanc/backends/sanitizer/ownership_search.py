from __future__ import annotations

from dataclasses import dataclass, field

from leanc.backends.sanitizer.ownership_analysis import (
    LOST_DURING_CALL,
    NOT_LOCALISED,
    UNREACHABLE_BY_NEXT_EVENT,
    UNREACHABLE_BY_RETURN,
    Allocation,
    OwnershipLossFinding,
    TraceRun,
    call_chain,
    is_inlined,
    leaves_image,
)
from leanc.backends.sanitizer.ownership_log import PHASE_AFTER, PHASE_IN, ProbeKey

MAX_SEARCH_ROUNDS = 3
MAX_PROBED_EXITS = 64
PHASES_IN_TIME_ORDER = (PHASE_IN, PHASE_AFTER)
DIVERGED_REPLAY = "the probe replay diverged from the recording run"
RELEASED_IN_PROBE = "the probe replay released a block the recording run leaked"
PROBES_NOT_RUN = "the probe replay did not run exactly the requested probes"


@dataclass
class LossSearch:
    allocation: Allocation
    candidates: list[int]
    low: int = 0
    high: int = -1
    found: ProbeKey | None = None
    after_never_ran: ProbeKey | None = None
    sampled: set[int] = field(default_factory=set)

    @property
    def open(self) -> bool:
        return self.low <= self.high

    def sample(self, count: int) -> list[int]:
        span = self.high - self.low + 1
        if span <= count:
            indexes = range(self.low, self.high + 1)
        else:
            indexes = sorted({self.low + (k + 1) * span // count - 1 for k in range(count)})
        return [self.candidates[i] for i in indexes]


def start_searches(run: TraceRun, allocations: list[Allocation]) -> list[LossSearch]:
    ordered = [ordinal for ordinal, _ in sorted(run.exit_positions.items(), key=lambda item: item[1])]
    searches = []
    for allocation in allocations:
        candidates = [o for o in ordered if run.exit_positions[o] > allocation.position]
        searches.append(LossSearch(allocation, candidates, high=len(candidates) - 1))
    return searches


def next_probes(searches: list[LossSearch]) -> list[int]:
    pending = [s for s in searches if s.open]
    if not pending:
        return []
    share = max(1, MAX_PROBED_EXITS // len(pending))
    wanted: list[int] = []
    for search in pending:
        for ordinal in search.sample(share):
            if ordinal not in wanted and len(wanted) < MAX_PROBED_EXITS:
                wanted.append(ordinal)
    return sorted(wanted)


def _first_listed(search: LossSearch, probed: set[int], probes: dict[ProbeKey, frozenset[int]]) -> tuple[int, ProbeKey] | None:
    for index in range(search.low, search.high + 1):
        ordinal = search.candidates[index]
        if ordinal not in probed:
            continue
        for phase in PHASES_IN_TIME_ORDER:
            key = ProbeKey(ordinal, phase)
            if search.allocation.pointer in probes.get(key, frozenset()):
                return index, key
    return None


def narrow(search: LossSearch, probed: set[int], probes: dict[ProbeKey, frozenset[int]]) -> None:
    visible = [i for i in range(search.low, search.high + 1) if search.candidates[i] in probed]
    if not visible:
        search.low = search.high + 1
        return
    listed = _first_listed(search, probed, probes)
    if listed is None:
        if visible[-1] == len(search.candidates) - 1:
            search.after_never_ran = _missing_after_probe(search.candidates[-1], probes)
        search.low = visible[-1] + 1
        return
    index, key = listed
    search.found = key
    earlier = [i for i in visible if i < index]
    search.low = earlier[-1] + 1 if earlier else search.low
    search.high = index - 1


def _missing_after_probe(ordinal: int, probes: dict[ProbeKey, frozenset[int]]) -> ProbeKey | None:
    after = ProbeKey(ordinal, PHASE_AFTER)
    return after if ProbeKey(ordinal, PHASE_IN) in probes and after not in probes else None


def _lost_after_last_event(run: TraceRun, search: LossSearch) -> ProbeKey | None:
    key = search.after_never_ran
    if key is None:
        return None
    frame_index = run.exit_frames.get(key.exit_ordinal)
    return key if frame_index is not None and frame_index in search.allocation.frames else None


def classify(run: TraceRun, search: LossSearch) -> OwnershipLossFinding:
    allocation = search.allocation
    chain = call_chain(run, allocation)
    key = search.found or _lost_after_last_event(run, search)
    frame_index = run.exit_frames.get(key.exit_ordinal) if key else None
    cut = leaves_image(run, allocation)
    if key is None or frame_index is None:
        return OwnershipLossFinding(allocation, chain, NOT_LOCALISED, None, leaves_image=cut)
    frame = run.frames[frame_index]
    inlined = is_inlined(run, frame)
    if key.phase != PHASE_IN:
        return OwnershipLossFinding(allocation, chain, UNREACHABLE_BY_NEXT_EVENT, frame, inlined, cut)
    loss = LOST_DURING_CALL if frame_index in allocation.frames else UNREACHABLE_BY_RETURN
    return OwnershipLossFinding(allocation, chain, loss, frame, inlined, cut)


def probe_counterparts(record: TraceRun, probe: TraceRun, allocations: list[Allocation]) -> dict[int, int] | str:
    if record.signature != probe.signature or len(record.allocations) != len(probe.allocations):
        return DIVERGED_REPLAY
    counterparts: dict[int, int] = {}
    for allocation in allocations:
        counterpart = probe.allocations[allocation.order]
        if probe.live.get(counterpart.pointer) != allocation.order:
            return RELEASED_IN_PROBE
        counterparts[counterpart.pointer] = allocation.pointer
    return counterparts


def in_record_terms(probes: dict[ProbeKey, frozenset[int]], counterparts: dict[int, int]) -> dict[ProbeKey, frozenset[int]]:
    return {key: frozenset(counterparts[p] for p in leaked if p in counterparts) for key, leaked in probes.items()}


def probes_ran(probed: list[int], probes: dict[ProbeKey, frozenset[int]]) -> str | None:
    ran = {key.exit_ordinal for key in probes if key.phase == PHASE_IN}
    return None if ran == set(probed) else PROBES_NOT_RUN
