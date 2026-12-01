from __future__ import annotations

import os
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from leanc.rules.include_trace import IncludeTrace, include_trace
from leanc.rules.unit_text import UnitTextFacts, unit_text_facts
from leanc.toolchain.context import BackendContext

__all__ = [
    "ALIASED_ENTRY_CONSEQUENCE",
    "ALIAS_ROOTS",
    "INCLUDE_TRACE_FLAGS",
    "IncludeComparison",
    "Verifier",
    "compare_includes",
    "entered_files_summary",
    "include_trace_argv",
    "read_include_list",
]

ALIAS_ROOTS = ("/proc", "/dev")
POSIX_SEPARATOR = "/"
INCLUDE_LIST_ENCODING = "utf-8"
INCLUDE_LIST_ERRORS = "surrogateescape"
INCLUDE_TRACE_FLAGS = ("-dI", "-w", "-H", "-fshow-skipped-includes")
HEADER_INCLUDE_FILE_FLAGS = ("-Xclang", "-header-include-file", "-Xclang")
SNAPSHOT_TEXT_ERRORS = "replace"
MAX_LISTED_INCLUDES = 5
NOTHING_ENTERED = "nothing"
ALIASED_ENTRY_CONSEQUENCE = (
    "through /proc or /dev, a path that names another file for the tool than for Lean C, so the files the two "
    "preprocessors enter cannot be compared; no verdict is possible"
)
LINE_MARKERS_PROBLEM = (
    "sets line markers (#line, a GNU linemarker or a ??= trigraph), so the preprocessors' output would not show "
    "which files they read"
)
C23_CONDITIONAL_PROBLEM = "uses #elifdef or #elifndef, which clang honours and Frama-C's gcc -std=c11 does not"


class Verifier(Enum):
    CBMC = "cbmc"
    FRAMA_C = "frama-c"

    @property
    def snapshot_only(self) -> bool:
        return self is Verifier.FRAMA_C

    @property
    def strict_iso(self) -> bool:
        return self is Verifier.FRAMA_C


class IncludeKind(Enum):
    SNAPSHOT = "snapshot"
    OUTSIDE = "outside"


@dataclass(frozen=True)
class IncludeKey:
    kind: IncludeKind
    name: str


@dataclass(frozen=True)
class ComparedInclude:
    key: IncludeKey
    entered: bool
    empty: bool
    reentry: bool


@dataclass(frozen=True)
class IncludeComparison:
    aliased: tuple[str, ...] = ()
    trace_problem: str | None = None
    unit_problem: str | None = None
    first_difference: int | None = None
    by_clang: tuple[str, ...] = ()
    by_verifier: tuple[str, ...] = ()


def include_trace_argv(argv: list[str], include_list: Path) -> list[str]:
    return [*argv[:-1], *INCLUDE_TRACE_FLAGS, *HEADER_INCLUDE_FILE_FLAGS, str(include_list), argv[-1]]


def read_include_list(include_list: Path) -> list[str] | None:
    if not include_list.is_file():
        return None
    text = include_list.read_bytes().decode(INCLUDE_LIST_ENCODING, INCLUDE_LIST_ERRORS)
    return [line for line in text.split("\n") if line]


def _within(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


@dataclass
class _Resolver:
    cwd: str
    snapshot: str
    owned: tuple[str, ...]
    snapshot_only: bool
    aliased: list[str] = field(default_factory=list)

    def resolved(self, name: str) -> str:
        joined = os.path.join(self.cwd, name)
        path = os.path.realpath(joined)
        if any(_within(os.path.normpath(joined), root) or _within(path, root) for root in ALIAS_ROOTS):
            self.aliased.append(name)
        return path

    def in_snapshot(self, path: str) -> bool:
        return _within(path, self.snapshot) and path != self.snapshot

    def key(self, path: str, system: bool) -> IncludeKey | None:
        if self.in_snapshot(path):
            return IncludeKey(IncludeKind.SNAPSHOT, os.path.relpath(path, self.snapshot).replace(os.sep, POSIX_SEPARATOR))
        if self.snapshot_only or (system and not any(_within(path, root) for root in self.owned)):
            return None
        return IncludeKey(IncludeKind.OUTSIDE, path)


def _verifier_includes(trace: IncludeTrace, resolver: _Resolver) -> list[ComparedInclude]:
    compared: list[ComparedInclude] = []
    entered: set[str] = set()
    for span in trace.spans:
        path = resolver.resolved(span.name)
        key = resolver.key(path, span.system)
        if key is not None:
            compared.append(ComparedInclude(key, True, span.empty, path in entered))
        entered.add(path)
    return compared


def _clang_includes(trace: IncludeTrace, include_list: list[str], resolver: _Resolver) -> list[ComparedInclude] | str:
    if len(trace.directives) != len(include_list):
        return f"clang listed {len(include_list)} includes for {len(trace.directives)} include directives"
    system_of: dict[str, bool] = {}
    compared: list[ComparedInclude] = []
    for directive, listed in zip(trace.directives, include_list):
        path = resolver.resolved(listed)
        reentry = path in system_of
        if directive.span is not None:
            span = trace.spans[directive.span]
            if resolver.resolved(span.name) != path:
                return f"clang listed {listed} where its text enters {span.name}"
            system_of[path] = span.system
        elif not reentry:
            return f"clang listed a skipped include of {listed} before entering it"
        key = resolver.key(path, system_of[path])
        if key is not None:
            empty = directive.span is None or trace.spans[directive.span].empty
            compared.append(ComparedInclude(key, directive.span is not None, empty, reentry))
    return compared


def _unit_files(resolver: _Resolver, traces: tuple[IncludeTrace, ...], source: str) -> list[str]:
    paths = [resolver.resolved(source), *(resolver.resolved(span.name) for trace in traces for span in trace.spans)]
    return [path for path in dict.fromkeys(paths) if resolver.in_snapshot(path) and os.path.isfile(path)]


def _unit_facts(resolver: _Resolver, traces: tuple[IncludeTrace, ...], source: str) -> dict[str, UnitTextFacts]:
    return {
        os.path.relpath(path, resolver.snapshot).replace(os.sep, POSIX_SEPARATOR): unit_text_facts(
            Path(path).read_text(encoding="utf-8", errors=SNAPSHOT_TEXT_ERRORS)
        )
        for path in _unit_files(resolver, traces, source)
    }


def _unit_problem(facts: dict[str, UnitTextFacts], verifier: Verifier) -> str | None:
    for rel, fact in facts.items():
        if fact.sets_line_markers:
            return f"{rel} {LINE_MARKERS_PROBLEM}"
        if verifier.strict_iso and fact.c23_conditional:
            return f"{rel} {C23_CONDITIONAL_PROBLEM}"
    return None


def _shown(entries: list[ComparedInclude], start: int) -> tuple[str, ...]:
    return tuple(entry.key.name for entry in entries[start:] if entry.entered)


def _merged(clang: list[ComparedInclude], verifier: list[ComparedInclude], drops: bool) -> IncludeComparison:
    position = 0
    for index, include in enumerate(clang):
        nxt = verifier[position] if position < len(verifier) else None
        matches = nxt is not None and nxt.key == include.key
        if include.entered and not matches:
            return IncludeComparison(first_difference=index, by_clang=_shown(clang, index), by_verifier=_shown(verifier, position))
        if include.entered or (matches and drops and nxt.empty and nxt.reentry):
            position += 1
    if position != len(verifier):
        return IncludeComparison(first_difference=len(clang), by_verifier=_shown(verifier, position))
    return IncludeComparison()


def compare_includes(
    ctx: BackendContext, source: str, clang_text: str, include_list: list[str], verifier_text: str, *, verifier: Verifier
) -> IncludeComparison:
    owned = (os.path.realpath(ctx.run_dir), os.path.realpath(ctx.project_root))
    resolver = _Resolver(os.path.abspath(ctx.snapshot_dir), os.path.realpath(ctx.snapshot_dir), owned, verifier.snapshot_only)
    traces = (include_trace(clang_text, directive_lines=True), include_trace(verifier_text, directive_lines=False))
    clang = _clang_includes(traces[0], include_list, resolver)
    verified = _verifier_includes(traces[1], resolver)
    if resolver.aliased:
        return IncludeComparison(aliased=tuple(dict.fromkeys(resolver.aliased)))
    if isinstance(clang, str):
        return IncludeComparison(trace_problem=clang)
    facts = _unit_facts(resolver, traces, source)
    problem = _unit_problem(facts, verifier)
    if problem is not None:
        return IncludeComparison(unit_problem=problem)
    return _merged(clang, verified, not any(fact.lexically_divergent for fact in facts.values()))


def _listed(files: tuple[str, ...]) -> str:
    listed = ", ".join(files[:MAX_LISTED_INCLUDES])
    more = f" (+{len(files) - MAX_LISTED_INCLUDES} more)" if len(files) > MAX_LISTED_INCLUDES else ""
    return listed + more if files else NOTHING_ENTERED


def entered_files_summary(source: str, verifier: str, label: str, comparison: IncludeComparison, consequence: str) -> str | None:
    if comparison.aliased:
        return f"clang -E or {verifier} of {source} enters {_listed(comparison.aliased)} {ALIASED_ENTRY_CONSEQUENCE}"
    if comparison.trace_problem is not None:
        return f"clang's include trace of {source} cannot be read ({comparison.trace_problem}), {consequence}"
    if comparison.unit_problem is not None:
        return f"the includes of {source} cannot be compared: {comparison.unit_problem}, {consequence}"
    if comparison.first_difference is None:
        return None
    return (
        f"clang -E and {verifier} of {source} enter different files from include {comparison.first_difference + 1} "
        f"(clang: {_listed(comparison.by_clang)}; {label}: {_listed(comparison.by_verifier)}), {consequence}"
    )
