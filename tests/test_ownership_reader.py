from __future__ import annotations

import re
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from ownership_reader_support import (
    ALLOC_SITE,
    CALL,
    CALLER,
    CALLER_SITE,
    FREE_SITE,
    MAKE,
    MAKE_SITE,
    P1,
    P2,
    PROJECT_FILES,
    SCOPE,
    SETTER,
    SETTER_SITE,
    classify_logs,
    leak_failure,
    trace_model,
    trace_of,
    without_checks,
)

from leanc.backends.sanitizer import ownership
from leanc.backends.sanitizer.frames import CALL_STACK_MAX_FRAMES
from leanc.backends.sanitizer.ownership_analysis import (
    NOT_LOCALISED,
    OUTSIDE_IMAGE,
    UNREACHABLE_BY_NEXT_EVENT,
    UNREACHABLE_BY_RETURN,
    OwnershipLossFinding,
    call_chain,
    is_inlined,
    leaked_allocations,
)
from leanc.backends.sanitizer.ownership_attach import (
    ATTACHED_TO_TRUNCATED_STACK,
    AttachScope,
    TraceCandidate,
    attach_traces,
)
from leanc.backends.sanitizer.ownership_log import MAX_EVENTS, ProbeKey, parse_events
from leanc.backends.sanitizer.ownership_replay import (
    MAX_PROBE_OUTPUT_BYTES,
    Replay,
    replay_limits,
)
from leanc.backends.sanitizer.ownership_search import (
    DIVERGED_REPLAY,
    MAX_PROBED_EXITS,
    PROBES_NOT_RUN,
    RELEASED_IN_PROBE,
    classify,
    probe_counterparts,
    probes_ran,
    start_searches,
)
from leanc.backends.sanitizer.ownership_symbols import CodeAddress, Symbolized
from leanc.foundation.models import OWNERSHIP_LOSS_TEXT, Location
from leanc.foundation.runner import Limits

RUNTIME_SOURCE = Path(__file__).resolve().parents[1] / "leanc" / "data" / "runtime" / "ownership_trace.c"
LARGE_RECORD, LARGE_PROBE = "0x7fea7e056800", "0x7f1107256800"
DRIVER_LINE = ("tests/test_join.c", 38)
CALLBACK_LINE = ("src/join.c", 40)


def _session(probe: Replay, monkeypatch) -> SimpleNamespace:
    monkeypatch.setattr(ownership, "replay", lambda *args: probe)
    return SimpleNamespace(out_of_time=lambda: False, replays=None)


def _search(record_text: str, probe_text: str, probes: dict[ProbeKey, frozenset[int]], monkeypatch, direct=(P1,)):
    record = trace_of(record_text)
    allocations = leaked_allocations(record, frozenset(int(p, 16) for p in direct)).allocations
    session = _session(Replay(run=trace_of(probe_text), probes=probes), monkeypatch)
    return ownership._search_losses(session, 0, SimpleNamespace(), record, allocations)


def test_direct_leaks_missing_from_the_trace_get_a_neutral_note_not_no_direct_leak():
    run = trace_of(CALL)
    selection = leaked_allocations(run, frozenset({int(P1, 16), int(P2, 16)}))
    assert selection.untraced == 1 and len(selection.allocations) == 1
    notes = ownership._selection_notes(selection, 2)
    assert ownership.NOT_REPRODUCED not in notes and ownership.UNTRACED_DIRECT_LEAKS.format(count=1) in notes
    unrecorded_only = leaked_allocations(trace_of(f"E {MAKE} {MAKE_SITE}\nX 1 {MAKE} {MAKE_SITE}\n"), frozenset({int(P2, 16)}))
    assert ownership._selection_notes(unrecorded_only, 1) == [ownership.UNTRACED_DIRECT_LEAKS.format(count=1)]
    assert ownership._selection_notes(leaked_allocations(run, frozenset()), 0) == [ownership.NOT_REPRODUCED]


def test_a_traced_block_freed_and_its_address_reused_outside_the_wrappers_counts_as_untraced():
    run = trace_of(f"A {P1} 6 {ALLOC_SITE}\nF {P1} {FREE_SITE}\n")
    assert leaked_allocations(run, frozenset({int(P1, 16)})).untraced == 1


def test_addresses_outside_the_image_are_never_symbolized_and_do_not_cost_release_sites():
    run = trace_of(f"E {MAKE} 0x0\nA {P1} 6 {ALLOC_SITE}\nX 1 {MAKE} 0x0\n")
    [allocation] = leaked_allocations(run, frozenset({int(P1, 16)})).allocations
    finding = OwnershipLossFinding(allocation, (), UNREACHABLE_BY_RETURN, run.frames[0])
    real_sites = [0x10 * i for i in range(1, ownership.MAX_RELEASE_SITES + 2)]
    session = SimpleNamespace(releases={allocation.site: [OUTSIDE_IMAGE, *real_sites]})
    addresses = ownership._addresses(session, finding)
    assert all(a.offset != OUTSIDE_IMAGE for a in addresses)
    assert ownership._release_sites(session, finding) == real_sites[: ownership.MAX_RELEASE_SITES]
    alloc_at_zero = OwnershipLossFinding(SimpleNamespace(site=OUTSIDE_IMAGE), (), NOT_LOCALISED, None)
    assert ownership._addresses(SimpleNamespace(releases={}), alloc_at_zero) == []


def test_a_frame_entered_from_outside_the_image_claims_no_return_site():
    run = trace_of(f"E {MAKE} 0x0\nA {P1} 6 {ALLOC_SITE}\nX 1 {MAKE} 0x0\n")
    [allocation] = leaked_allocations(run, frozenset({int(P1, 16)})).allocations
    finding = OwnershipLossFinding(allocation, (), UNREACHABLE_BY_RETURN, run.frames[0])
    location = Location(file="src/join.c", line=22, function="join_with_sep")
    symbols = Symbolized(
        locations={CodeAddress(allocation.site, True): location},
        functions={CodeAddress(int(MAKE, 16), False): location},
    )
    candidate = ownership._candidate(SimpleNamespace(releases={}), "case", finding, symbols)
    assert candidate is not None and candidate.trace.returned_to is None and not candidate.cut
    [search] = start_searches(run, [allocation])
    entered_from_libc = classify(run, search)
    assert entered_from_libc.leaves_image
    assert ownership._candidate(SimpleNamespace(releases={}), "case", entered_from_libc, symbols).cut


def test_a_loss_after_the_last_traced_exit_is_named_when_the_frame_held_the_block():
    probe = CALL + "C 1 in 0\n"
    [finding] = classify_logs(without_checks(probe), probe, {})
    assert finding.loss == UNREACHABLE_BY_NEXT_EVENT and finding.frame.function == int(MAKE, 16)
    assert "before the program exited" in OWNERSHIP_LOSS_TEXT[UNREACHABLE_BY_NEXT_EVENT]


def test_a_missing_after_probe_never_blames_a_frame_off_the_allocation_stack():
    probe = f"A {P1} 6 {ALLOC_SITE}\nE {SETTER} {SETTER_SITE}\nX 1 {SETTER} {SETTER_SITE}\nC 1 in 0\n"
    [finding] = classify_logs(without_checks(probe), probe, {})
    assert finding.loss == NOT_LOCALISED and finding.frame is None


def test_an_after_probe_that_ran_and_found_the_block_reachable_stays_not_localised():
    probe = CALL + f"C 1 in 0\nC 1 after 0\nA {P2} 4 {ALLOC_SITE}\n"
    [finding] = classify_logs(without_checks(probe), probe, {})
    assert finding.loss == NOT_LOCALISED


def test_a_key_found_earlier_is_kept_when_the_last_after_probe_never_ran(monkeypatch):
    probe = f"{CALL}C 1 in 1\nE {SETTER} {SETTER_SITE}\nX 2 {SETTER} {SETTER_SITE}\nC 2 in 0\n"
    record = without_checks(probe)
    probes = {ProbeKey(1, "in"): frozenset({int(P1, 16)}), ProbeKey(1, "after"): frozenset(), ProbeKey(2, "in"): frozenset()}
    [finding] = _search(record, probe, probes, monkeypatch)
    assert finding.frame.function == int(MAKE, 16)


def test_probe_replays_get_their_own_output_budget_and_recordings_keep_the_case_limit():
    case = Limits(max_output_bytes=1 << 20)
    assert replay_limits(case, None) is case
    raised = replay_limits(case, [1, 2, 3]).max_output_bytes
    assert case.max_output_bytes < raised <= MAX_PROBE_OUTPUT_BYTES
    near_cap = Limits(max_output_bytes=MAX_PROBE_OUTPUT_BYTES - 1)
    assert replay_limits(near_cap, list(range(MAX_PROBED_EXITS))).max_output_bytes == MAX_PROBE_OUTPUT_BYTES
    huge = Limits(max_output_bytes=2 * MAX_PROBE_OUTPUT_BYTES)
    assert replay_limits(huge, [1]).max_output_bytes == huge.max_output_bytes


def test_a_block_at_a_new_address_in_the_probe_replay_is_mapped_by_allocation_order(monkeypatch):
    record = f"E {MAKE} {MAKE_SITE}\nA {LARGE_RECORD} 1048576 {ALLOC_SITE}\nX 1 {MAKE} {MAKE_SITE}\n"
    probe = record.replace(LARGE_RECORD, LARGE_PROBE)
    probes = {ProbeKey(1, "in"): frozenset({int(LARGE_PROBE, 16)}), ProbeKey(1, "after"): frozenset()}
    [finding] = _search(record, probe, probes, monkeypatch, direct=(LARGE_RECORD,))
    assert finding.loss != NOT_LOCALISED and finding.frame.function == int(MAKE, 16)


def test_a_probe_replay_that_released_the_leaked_block_is_rejected():
    record = trace_of(f"A 0x1000 6 {ALLOC_SITE}\nA 0x2000 6 {ALLOC_SITE}\nF 0x2000 {FREE_SITE}\nA 0x2000 6 {ALLOC_SITE}\n")
    probe = trace_of(f"A 0x3000 6 {ALLOC_SITE}\nA 0x4000 6 {ALLOC_SITE}\nF 0x3000 {FREE_SITE}\nA 0x3000 6 {ALLOC_SITE}\n")
    assert record.signature == probe.signature
    allocations = leaked_allocations(record, frozenset({0x1000, 0x2000})).allocations
    assert probe_counterparts(record, probe, allocations) == RELEASED_IN_PROBE
    assert probe_counterparts(record, trace_of(CALL), allocations) == DIVERGED_REPLAY


def test_requested_probes_that_did_not_run_reject_the_probe_replay(monkeypatch):
    assert probes_ran([1, 2], {ProbeKey(1, "in"): frozenset(), ProbeKey(2, "in"): frozenset()}) is None
    assert probes_ran([2], {ProbeKey(2, "in"): frozenset()}) is None
    assert probes_ran([2, 10**12], {ProbeKey(2, "in"): frozenset()}) == PROBES_NOT_RUN
    assert _search(CALL, CALL, {}, monkeypatch) == PROBES_NOT_RUN


def test_the_runtime_and_the_reader_agree_on_the_probe_cap_and_ordinals_fit_the_parser():
    declared = re.search(r"\bMAX_PROBED_EXITS = (\d+)\b", RUNTIME_SOURCE.read_text(encoding="utf-8"))
    assert declared is not None and int(declared.group(1)) == MAX_PROBED_EXITS
    assert len(str(MAX_EVENTS)) <= 12


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", []),
        ("\n", "line 1 of the ownership log is not a trace event"),
        ("T\nT\nx\n", "line 3 of the ownership log is not a trace event"),
        ("T\n" * (MAX_EVENTS + 1), f"the ownership log has more than {MAX_EVENTS} events"),
    ],
)
def test_parse_events_keeps_its_messages_while_reading_lines_lazily(text, expected):
    result = parse_events(text)
    assert result == expected if isinstance(expected, str) else [e.kind for e in result] == expected


def test_self_recursion_through_one_call_site_keeps_the_return_site_but_still_collapses_the_chain():
    run = trace_of(
        f"E {MAKE} {CALLER_SITE}\nE {MAKE} {MAKE_SITE}\nE {MAKE} {MAKE_SITE}\nE {MAKE} {MAKE_SITE}\n"
        f"A {P1} 6 {ALLOC_SITE}\nX 1 {MAKE} {MAKE_SITE}\nX 2 {MAKE} {MAKE_SITE}\nX 3 {MAKE} {MAKE_SITE}\n"
        f"X 4 {MAKE} {CALLER_SITE}\n"
    )
    [allocation] = leaked_allocations(run, frozenset({int(P1, 16)})).allocations
    assert not any(is_inlined(run, run.frames[i]) for i in allocation.frames)
    assert call_chain(run, allocation) == (int(MAKE_SITE, 16), int(CALLER_SITE, 16))
    inlined = trace_of(f"E {CALLER} {CALLER_SITE}\nE {MAKE} {CALLER_SITE}\nX 1 {MAKE} {CALLER_SITE}\nX 2 {CALLER} {CALLER_SITE}\n")
    assert is_inlined(inlined, inlined.frames[1])


def test_a_chain_through_a_non_project_call_site_is_kept_and_marked_cut():
    interceptor_site = 0x9D11D
    run = trace_of(f"E {MAKE} {hex(interceptor_site)}\nA {P1} 6 {ALLOC_SITE}\nX 1 {MAKE} {hex(interceptor_site)}\n")
    [allocation] = leaked_allocations(run, frozenset({int(P1, 16)})).allocations
    finding = OwnershipLossFinding(allocation, (interceptor_site,), NOT_LOCALISED, None)
    location = Location(file="src/join.c", line=22, function="join_with_sep")
    symbols = Symbolized(locations={CodeAddress(allocation.site, True): location})
    candidate = ownership._candidate(SimpleNamespace(releases={}), "case", finding, symbols)
    assert candidate is not None and candidate.cut and candidate.chain == (("src/join.c", 22),)


def _callback_failure(*frames: str, suffix: str = "") -> object:
    failure = leak_failure(suffix=suffix)
    failure.call_stack = [failure.call_stack[0], "#1 join_with_sep src/join.c:22:17", *frames]
    return failure


def test_a_chain_cut_at_a_non_project_call_site_attaches_only_through_a_non_project_frame():
    cut = TraceCandidate(trace_model(function="callback"), (("src/join.c", 22), CALLBACK_LINE), cut=True)
    through_libc = _callback_failure("#2 cmp src/join.c:40:3", "#3 0x7f in qsort_r (/lib/libc.so.6+0x1)", "#4 main tests/test_join.c:60:5")
    direct = _callback_failure("#2 cmp src/join.c:40:3", "#3 main tests/test_join.c:38:14", suffix="#2")
    notes = attach_traces([cut], [through_libc, direct], SCOPE)
    assert through_libc.ownership_trace is not None and direct.ownership_trace is None
    assert notes[1].endswith("no traced allocation matches its allocation stack")
    inlined_caller = _callback_failure("#2 cmp src/join.c:40:3", "#3 helper src/join.c:45:7", "#4 0x7f in qsort_r (/lib/libc.so.6+0x1)")
    attach_traces([cut], [inlined_caller], SCOPE)
    assert inlined_caller.ownership_trace is not None


def _deep_failure(depth: int) -> object:
    failure = leak_failure()
    recursion = [f"#{i + 2} walk src/join.c:30:5" for i in range(depth)]
    failure.call_stack = [failure.call_stack[0], "#1 join_with_sep src/join.c:22:17", *recursion][:CALL_STACK_MAX_FRAMES]
    return failure


def test_a_cut_allocation_stack_matches_by_its_visible_frames_only_when_every_leak_was_searched():
    candidate = TraceCandidate(trace_model(), (("src/join.c", 22), ("src/join.c", 30), DRIVER_LINE))
    strict_only = _deep_failure(40)
    attach_traces([candidate], [strict_only], SCOPE)
    assert strict_only.ownership_trace is None
    complete = AttachScope(project_files=frozenset(PROJECT_FILES), truncated_stacks=True)
    deep = _deep_failure(40)
    assert attach_traces([candidate], [deep], complete) == [f"{deep.id}: {ATTACHED_TO_TRUNCATED_STACK}"]
    shallow = _deep_failure(3)
    attach_traces([candidate], [shallow], complete)
    assert shallow.ownership_trace is None
    other_middle = TraceCandidate(trace_model(function="other"), (("src/join.c", 22), ("src/join.c", 31), DRIVER_LINE))
    other = _deep_failure(40)
    attach_traces([other_middle], [other], complete)
    assert other.ownership_trace is None
    sibling = TraceCandidate(trace_model(function="sibling"), (("src/join.c", 22), ("src/join.c", 30), ("tests/test_join.c", 52)))
    both = _deep_failure(40)
    notes = attach_traces([candidate, sibling], [both], complete)
    assert both.ownership_trace is None and "conflicting evidence" in notes[0]


def test_budget_or_symbolizer_problems_never_enable_truncated_matching(monkeypatch):
    cases = [SimpleNamespace(name="separator_in_field")]
    spec = SimpleNamespace(tests=SimpleNamespace(cases=cases), sources=SimpleNamespace(editable=["src/join.c"]))
    inputs = SimpleNamespace(ctx=SimpleNamespace(spec=spec), project_files=set(PROJECT_FILES))
    session = ownership._Session(SimpleNamespace(inputs=inputs, binary=None, invocations=[]), "symbolizer", time.monotonic() + 60)
    record = Replay(run=trace_of(CALL))
    record.leaked_at_exit = type(record.leaked_at_exit)(direct=frozenset({int(P1, 16), int(P2, 16)}))
    searched = OwnershipLossFinding(record.run.allocations[0], (), NOT_LOCALISED, None)
    monkeypatch.setattr(ownership, "_search_losses", lambda *args: [searched])
    monkeypatch.setattr(ownership, "symbolize", lambda *args: Symbolized())
    seen: list[AttachScope] = []
    monkeypatch.setattr(ownership, "attach_traces", lambda candidates, failures, scope: seen.append(scope) or [])
    notes = ownership._trace_case(session, 0, cases[0], record, [])
    assert ownership.UNTRACED_DIRECT_LEAKS.format(count=1) in notes and not seen[0].truncated_stacks



def test_a_reachable_block_from_a_leaking_site_disables_truncated_matching():
    run = trace_of(f"A {P1} 6 {ALLOC_SITE}\nA {P2} 6 {ALLOC_SITE}\nA 0x502000000050 6 {FREE_SITE}\n")
    selection = leaked_allocations(run, frozenset({int(P1, 16)}))
    assert selection.reachable_at_leaking_sites == 1
    assert leaked_allocations(run, frozenset({int(P1, 16), int(P2, 16)})).reachable_at_leaking_sites == 0


def test_a_reachable_block_at_a_leaking_site_turns_truncated_matching_off(monkeypatch):
    cases = [SimpleNamespace(name="separator_in_field")]
    spec = SimpleNamespace(tests=SimpleNamespace(cases=cases), sources=SimpleNamespace(editable=["src/join.c"]))
    inputs = SimpleNamespace(ctx=SimpleNamespace(spec=spec), project_files=set(PROJECT_FILES))
    session = ownership._Session(SimpleNamespace(inputs=inputs, binary=None, invocations=[]), "symbolizer", time.monotonic() + 60)
    record = Replay(run=trace_of(f"A {P1} 6 {ALLOC_SITE}\nA {P2} 6 {ALLOC_SITE}\n"))
    record.leaked_at_exit = type(record.leaked_at_exit)(direct=frozenset({int(P1, 16)}))
    searched = OwnershipLossFinding(record.run.allocations[0], (), NOT_LOCALISED, None)
    monkeypatch.setattr(ownership, "_search_losses", lambda *args: [searched])
    monkeypatch.setattr(ownership, "symbolize", lambda *args: Symbolized())
    seen: list[AttachScope] = []
    monkeypatch.setattr(ownership, "attach_traces", lambda candidates, failures, scope: seen.append(scope) or [])
    monkeypatch.setattr(ownership, "_candidate", lambda *args: TraceCandidate(trace_model(), (("src/join.c", 22),)))
    ownership._trace_case(session, 0, cases[0], record, [])
    assert not seen[0].truncated_stacks
    record.leaked_at_exit = type(record.leaked_at_exit)(direct=frozenset({int(P1, 16), int(P2, 16)}))
    ownership._trace_case(session, 0, cases[0], record, [])
    assert seen[1].truncated_stacks
