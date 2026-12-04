from __future__ import annotations

import re
from dataclasses import dataclass

from leanc.backends.sanitizer.frames import CALL_STACK_MAX_FRAMES
from leanc.foundation.models import FailureReport, MemoryOwnershipTrace

CALL_STACK_FRAME_RE = re.compile(r"^#\d+ .+ (?P<file>[^\s:]+):(?P<line>\d+)(?::\d+)?$")
SourceLine = tuple[str, int]
ATTACHED = "attached"
ATTACHED_TO_TRUNCATED_STACK = (
    f"attached (its allocation stack is cut at {CALL_STACK_MAX_FRAMES} frames; matched by the visible frames only)"
)


@dataclass(frozen=True)
class TraceCandidate:
    trace: MemoryOwnershipTrace
    chain: tuple[SourceLine, ...]
    cut: bool = False


@dataclass(frozen=True)
class AttachScope:
    project_files: frozenset[str]
    editable_files: frozenset[str] = frozenset()
    truncated_stacks: bool = False


def _project_line(frame: str, project_files: frozenset[str] | set[str]) -> SourceLine | None:
    match = CALL_STACK_FRAME_RE.match(frame)
    if match and match.group("file") in project_files:
        return match.group("file"), int(match.group("line"))
    return None


def failure_chain(failure: FailureReport, project_files: frozenset[str] | set[str]) -> tuple[SourceLine, ...]:
    return tuple(line for frame in failure.call_stack if (line := _project_line(frame, project_files)) is not None)


def _frames_from_first_project_line(failure: FailureReport, project_files: frozenset[str]) -> list[SourceLine | None]:
    lines = [_project_line(frame, project_files) for frame in failure.call_stack]
    first = next((index for index, line in enumerate(lines) if line is not None), len(lines))
    return lines[first:]


def _in_order_within(needle: tuple[SourceLine, ...], haystack: tuple[SourceLine, ...]) -> bool:
    remaining = iter(haystack)
    return all(line in remaining for line in needle)


def _index_from(frames: list[SourceLine | None], line: SourceLine, start: int) -> int | None:
    return next((index for index in range(start, len(frames)) if frames[index] == line), None)


def _continues_outside_project(candidate: TraceCandidate, frames: list[SourceLine | None], editable_files: frozenset[str]) -> bool:
    position = -1
    for line in candidate.chain:
        found = _index_from(frames, line, position + 1)
        if found is None:
            return False
        position = found
    for frame in frames[position + 1 :]:
        if frame is None:
            return True
        if frame[0] not in editable_files:
            return False
    return False


def _anchored(candidate: TraceCandidate, failure: FailureReport, chain: tuple[SourceLine, ...]) -> bool:
    location = failure.location
    if location is None or not candidate.chain or candidate.chain[0] != (location.file, location.line):
        return False
    return bool(chain) and chain[0] == candidate.chain[0]


def _matches(candidate: TraceCandidate, failure: FailureReport, chain: tuple[SourceLine, ...], scope: AttachScope) -> bool:
    if not _anchored(candidate, failure, chain) or not _in_order_within(candidate.chain[1:], chain[1:]):
        return False
    if not candidate.cut:
        return True
    frames = _frames_from_first_project_line(failure, scope.project_files)
    return _continues_outside_project(candidate, frames, scope.editable_files)


def _prefix_reaches_end(needle: tuple[SourceLine, ...], haystack: tuple[SourceLine, ...]) -> bool:
    frames: list[SourceLine | None] = list(haystack)
    position = 0
    for line in needle:
        found = _index_from(frames, line, position)
        if found is None:
            return False
        position = found + 1
        while position < len(haystack) and haystack[position] == line:
            position += 1
        if position == len(haystack):
            return True
    return False


def _matches_truncated(candidate: TraceCandidate, failure: FailureReport, chain: tuple[SourceLine, ...]) -> bool:
    if candidate.cut or len(failure.call_stack) < CALL_STACK_MAX_FRAMES:
        return False
    return _anchored(candidate, failure, chain) and _prefix_reaches_end(candidate.chain[1:], chain[1:])


def _evidence_key(trace: MemoryOwnershipTrace) -> str:
    return trace.model_dump_json(exclude={"test_case"})


def attach_traces(candidates: list[TraceCandidate], failures: list[FailureReport], scope: AttachScope) -> list[str]:
    notes = []
    for failure in failures:
        chain = failure_chain(failure, scope.project_files)
        strict = [c for c in candidates if _matches(c, failure, chain, scope)]
        truncated = [
            c for c in candidates if scope.truncated_stacks and c not in strict and _matches_truncated(c, failure, chain)
        ]
        matches = strict + truncated
        if not matches:
            notes.append(f"{failure.id}: no traced allocation matches its allocation stack")
            continue
        if len({_evidence_key(c.trace) for c in matches}) > 1:
            notes.append(f"{failure.id}: {len(matches)} traced allocations match with conflicting evidence; none attached")
            continue
        failure.ownership_trace = matches[0].trace
        notes.append(f"{failure.id}: {ATTACHED_TO_TRUNCATED_STACK if truncated else ATTACHED}")
    return notes
