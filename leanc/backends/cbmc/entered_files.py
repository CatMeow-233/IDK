from __future__ import annotations

import os
import posixpath
import re
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from leanc.rules.include_trace import MAIN_FILE, IncludeTrace, TracedSpan, include_trace
from leanc.toolchain.context import BackendContext

__all__ = [
    "ALIASED_ENTRY_CONSEQUENCE",
    "ALIAS_ROOTS",
    "INCLUDE_TRACE_FLAGS",
    "IncludeComparison",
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
LEXICAL_DIVERGENCE_RE = re.compile(r"\?\?[=/'()!<>-]|(?<![A-Za-z0-9_])(?:u8|[LuU])?R\"")
SNAPSHOT_TEXT_ERRORS = "replace"
MAX_LISTED_INCLUDES = 5
NOTHING_ENTERED = "nothing"
ALIASED_ENTRY_CONSEQUENCE = (
    "through /proc or /dev, a path that names another file for the tool than for Lean C, so the files the two "
    "preprocessors enter cannot be compared; no verdict is possible"
)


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
    system: bool


@dataclass(frozen=True)
class IncludeComparison:
    aliased: tuple[str, ...] = ()
    trace_problem: str | None = None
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
    outside_by_name: bool
    aliased: list[str] = field(default_factory=list)

    def resolved(self, name: str) -> str:
        joined = os.path.join(self.cwd, name)
        path = os.path.realpath(joined)
        if any(_within(os.path.normpath(joined), root) or _within(path, root) for root in ALIAS_ROOTS):
            self.aliased.append(name)
        return path

    def in_snapshot(self, path: str) -> bool:
        return _within(path, self.snapshot) and path != self.snapshot

    def parent_in_snapshot(self, spans: list[TracedSpan], parent: int | None) -> bool:
        return parent == MAIN_FILE or (parent is not None and self.in_snapshot(self.resolved(spans[parent].name)))

    def key(self, path: str, spelled: str, system: bool, parent_in_snapshot: bool) -> IncludeKey | None:
        if self.in_snapshot(path):
            return IncludeKey(IncludeKind.SNAPSHOT, os.path.relpath(path, self.snapshot).replace(os.sep, POSIX_SEPARATOR))
        if not parent_in_snapshot:
            return None
        return IncludeKey(IncludeKind.OUTSIDE, posixpath.basename(spelled) if system or self.outside_by_name else path)


def _verifier_includes(trace: IncludeTrace, resolver: _Resolver) -> list[ComparedInclude]:
    compared: list[ComparedInclude] = []
    entered: set[str] = set()
    for span in trace.spans:
        path = resolver.resolved(span.name)
        key = resolver.key(path, span.name, span.system, resolver.parent_in_snapshot(trace.spans, span.parent))
        if key is not None:
            compared.append(ComparedInclude(key, True, span.empty, path in entered, span.system))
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
        key = resolver.key(path, listed, system_of[path], resolver.parent_in_snapshot(trace.spans, directive.parent))
        if key is not None:
            empty = directive.span is None or trace.spans[directive.span].empty
            compared.append(ComparedInclude(key, directive.span is not None, empty, reentry, system_of[path]))
    return compared


def _lexically_shared(resolver: _Resolver, traces: tuple[IncludeTrace, ...], source: str) -> bool:
    paths = {resolver.resolved(source)} | {resolver.resolved(span.name) for trace in traces for span in trace.spans}
    for path in paths:
        if resolver.in_snapshot(path) and os.path.isfile(path):
            text = Path(path).read_text(encoding="utf-8", errors=SNAPSHOT_TEXT_ERRORS)
            if LEXICAL_DIVERGENCE_RE.search(text):
                return False
    return True


def _skippable_by_clang(entry: ComparedInclude) -> bool:
    return entry.key.kind is IncludeKind.OUTSIDE and entry.system and entry.reentry and entry.empty


def _shown(entries: list[ComparedInclude], start: int) -> tuple[str, ...]:
    return tuple(entry.key.name for entry in entries[start:] if entry.entered)


def _merged(clang: list[ComparedInclude], verifier: list[ComparedInclude], drops: bool) -> IncludeComparison:
    position = 0
    for index, include in enumerate(clang):
        nxt = verifier[position] if position < len(verifier) else None
        matches = nxt is not None and nxt.key == include.key
        if include.entered and not matches and _skippable_by_clang(include):
            continue
        if include.entered and not matches:
            return IncludeComparison(first_difference=index, by_clang=_shown(clang, index), by_verifier=_shown(verifier, position))
        if include.entered or (matches and drops and nxt.empty and nxt.reentry):
            position += 1
    if position != len(verifier):
        return IncludeComparison(first_difference=len(clang), by_verifier=_shown(verifier, position))
    return IncludeComparison()


def compare_includes(
    ctx: BackendContext, source: str, clang_text: str, include_list: list[str], verifier_text: str, *, outside_by_name: bool
) -> IncludeComparison:
    resolver = _Resolver(os.path.abspath(ctx.snapshot_dir), os.path.realpath(ctx.snapshot_dir), outside_by_name)
    clang_trace = include_trace(clang_text, directive_lines=True)
    verifier_trace = include_trace(verifier_text, directive_lines=False)
    clang = _clang_includes(clang_trace, include_list, resolver)
    verifier = _verifier_includes(verifier_trace, resolver)
    if resolver.aliased:
        return IncludeComparison(aliased=tuple(dict.fromkeys(resolver.aliased)))
    if isinstance(clang, str):
        return IncludeComparison(trace_problem=clang)
    return _merged(clang, verifier, _lexically_shared(resolver, (clang_trace, verifier_trace), source))


def _listed(files: tuple[str, ...]) -> str:
    listed = ", ".join(files[:MAX_LISTED_INCLUDES])
    more = f" (+{len(files) - MAX_LISTED_INCLUDES} more)" if len(files) > MAX_LISTED_INCLUDES else ""
    return listed + more if files else NOTHING_ENTERED


def entered_files_summary(source: str, verifier: str, label: str, comparison: IncludeComparison, consequence: str) -> str | None:
    if comparison.aliased:
        return f"clang -E or {verifier} of {source} enters {_listed(comparison.aliased)} {ALIASED_ENTRY_CONSEQUENCE}"
    if comparison.trace_problem is not None:
        return f"clang's include trace of {source} cannot be read ({comparison.trace_problem}), {consequence}"
    if comparison.first_difference is None:
        return None
    return (
        f"clang -E and {verifier} of {source} enter different files from include {comparison.first_difference + 1} "
        f"(clang: {_listed(comparison.by_clang)}; {label}: {_listed(comparison.by_verifier)}), {consequence}"
    )
