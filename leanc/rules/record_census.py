from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from leanc.rules.record_layout import RecordKind, record_label

__all__ = [
    "BUILTIN_RECORD_TAGS",
    "LaidOutRecord",
    "ListedRecord",
    "census_differences",
]

BUILTIN_RECORD_TAGS = frozenset({"__va_list_tag", "__NSConstantString_tag"})


@dataclass(frozen=True)
class LaidOutRecord:
    label: str
    kind: RecordKind | None = None
    tag: str | None = None
    line: int | None = None


@dataclass(frozen=True)
class ListedRecord:
    kind: RecordKind
    tag: str | None
    line: int | None
    typedef_names: frozenset[str] = frozenset()

    @property
    def label(self) -> str:
        return record_label(self.kind, self.tag)

    @property
    def declared(self) -> bool:
        return bool(self.line) or self.tag in BUILTIN_RECORD_TAGS


def _project_tag(tag: str | None) -> bool:
    return tag is not None and tag not in BUILTIN_RECORD_TAGS


def _tagged_differences(laid_out: Sequence[LaidOutRecord], listed: Sequence[ListedRecord]) -> list[str]:
    ours = Counter(record_label(record.kind, record.tag) for record in laid_out if record.kind is not None and _project_tag(record.tag))
    theirs = Counter(record.label for record in listed if _project_tag(record.tag))
    return [
        f"clang laid out {ours[label]} record(s) named {label} and its debug information lists {theirs[label]}"
        for label in sorted(set(ours) | set(theirs))
        if ours[label] != theirs[label]
    ]


def _taken(pool: list[ListedRecord], fits: Callable[[ListedRecord], bool]) -> bool:
    candidates = [record for record in pool if fits(record)]
    if not candidates:
        return False
    pool.remove(min(candidates, key=lambda record: len(record.typedef_names)))
    return True


def _unnamed_differences(laid_out: Sequence[LaidOutRecord], listed: Sequence[ListedRecord]) -> list[str]:
    pool = [record for record in listed if record.tag is None and record.declared]
    unnamed = [record for record in laid_out if record.tag is None]
    by_typedef = [record for record in unnamed if record.line is None]
    by_place = [record for record in unnamed if record.line is not None]
    unlisted_names = [record for record in by_typedef if not _taken(pool, lambda entry: record.label in entry.typedef_names)]
    missing = [record for record in by_place if not _taken(pool, lambda entry: (entry.kind, entry.line) == (record.kind, record.line))]
    missing += [record for record in unlisted_names if not _taken(pool, lambda entry: not entry.typedef_names)]
    differences = [f"clang laid out {record.label}, which its debug information does not list" for record in missing]
    differences.extend(
        f"the debug information lists an {record.label} at line {record.line} that clang's layout dump does not hold" for record in pool
    )
    return differences


def census_differences(laid_out: Sequence[LaidOutRecord], listed: Sequence[ListedRecord]) -> list[str]:
    differences = [f"the debug information lists {record.label} without a declaration line" for record in listed if not record.declared]
    differences.extend(_tagged_differences(laid_out, listed))
    differences.extend(_unnamed_differences(laid_out, listed))
    return differences
