from __future__ import annotations

from leanc.backends.sanitizer.ownership_analysis import (
    LOST_DURING_CALL,
    build_trace,
    leaked_allocations,
)
from leanc.backends.sanitizer.ownership_attach import AttachScope
from leanc.backends.sanitizer.ownership_log import (
    leaked_objects_per_probe,
    parse_events,
)
from leanc.backends.sanitizer.ownership_search import (
    classify,
    in_record_terms,
    narrow,
    probe_counterparts,
    start_searches,
)
from leanc.foundation.models import (
    CounterexampleInput,
    FailureReport,
    Location,
    MemoryOwnershipTrace,
)

P1, P2 = "0x502000000010", "0x502000000030"
MAKE, CALLER, SETTER = "0x100", "0x200", "0x300"
MAKE_SITE, CALLER_SITE, SETTER_SITE = "0x1075ca", "0x10800", "0x10900"
ALLOC_SITE, FREE_SITE, REALLOC_SITE = "0x10683c", "0x10733a", "0x10777a"
CALL = f"E {MAKE} {MAKE_SITE}\nA {P1} 6 {ALLOC_SITE}\nX 1 {MAKE} {MAKE_SITE}\n"
SITE = Location(file="src/join.c", line=22, function="join_with_sep")
PROJECT_FILES = {"src/join.c", "tests/test_join.c"}
SCOPE = AttachScope(project_files=frozenset(PROJECT_FILES), editable_files=frozenset({"src/join.c"}))


def leak_report(*pointers: str, kind: str = "Direct") -> str:
    objects = "".join(f"{p} (6 bytes)\n" for p in pointers)
    return (
        f"{kind} leak of 6 byte(s) in {len(pointers)} object(s) allocated from:\n    #0 0x1 in malloc\n"
        f"Objects leaked above:\n{objects}SUMMARY: AddressSanitizer: 6 byte(s) leaked in 1 allocation(s)."
    )


def events_of(text: str):
    events = parse_events(text)
    assert not isinstance(events, str), events
    return events


def trace_of(text: str):
    run = build_trace(events_of(text))
    assert not isinstance(run, str), run
    return run


def probe_stderr(text: str, listed: dict[tuple[int, str], tuple[str, ...]]) -> str:
    out = []
    for line in text.splitlines():
        if line.startswith("C "):
            _, ordinal, phase, result = line.split()
            out.append(f"LEANC-OWNERSHIP-CHECK {ordinal} {phase}")
            if result == "1":
                out.append(leak_report(*listed[(int(ordinal), phase)]))
    return "\n".join(out) + "\n"


def classify_logs(record_text: str, probe_text: str, listed, direct=(P1,)):
    record = trace_of(record_text)
    selection = leaked_allocations(record, frozenset(int(p, 16) for p in direct))
    events = events_of(probe_text)
    probes = leaked_objects_per_probe(probe_stderr(probe_text, listed), events)
    assert not isinstance(probes, str), probes
    counterparts = probe_counterparts(record, trace_of(probe_text), selection.allocations)
    if isinstance(counterparts, str):
        return counterparts
    searches = start_searches(record, selection.allocations)
    probed = {o for o, _ in record.exit_positions.items()}
    for search in searches:
        narrow(search, probed, in_record_terms(probes, counterparts))
    return [classify(record, search) for search in searches]


def without_checks(text: str) -> str:
    return "\n".join(line for line in text.splitlines() if not line.startswith("C ")) + "\n"


def trace_model(loss=LOST_DURING_CALL, function="join_with_sep") -> MemoryOwnershipTrace:
    return MemoryOwnershipTrace(
        test_case="separator_in_field",
        allocation=SITE,
        released_at=[Location(file="tests/test_join.c", line=28, function="expect_ok")],
        loss=loss,
        function=Location(file="src/join.c", line=5, function=function),
        returned_to=Location(file="tests/test_join.c", line=38, function="expect_err"),
    )


def leak_failure(trace=None, callers=("tests/test_join.c:38:14",), suffix="") -> FailureReport:
    return FailureReport(
        id="sanitizer:separator_in_field:lsan:memory-leak" + suffix,
        kind="runtime",
        tool="lsan",
        property_id="memory-leak",
        description="LeakSanitizer: Direct leak of 6 byte(s)",
        location=SITE,
        inputs=[CounterexampleInput(name="test_case", value="separator_in_field")],
        call_stack=[
            "#0 malloc /src/compiler-rt/asan_malloc_linux.cpp:69:3",
            "#1 join_with_sep src/join.c:22:17",
            *(f"#{i + 2} caller {c}" for i, c in enumerate(callers)),
        ],
        ownership_trace=trace,
    )
