from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum

__all__ = [
    "BITS_PER_BYTE",
    "LayoutFinding",
    "LayoutFindingKind",
    "Member",
    "Record",
    "RecordKind",
    "RecordSet",
    "compare_layouts",
    "layout_difference",
    "longest_member_before_padding",
    "record_label",
    "same_records",
    "show_bits",
]

BITS_PER_BYTE = 8
NOT_AN_ARRAY = -1
IDENTITY_TAG = "tag"
IDENTITY_PLACE = "place"
MAX_LISTED_EXTENTS = 3
UNNAMED_MEMBER = "<unnamed>"
NO_EXTENTS = "none"
UNNAMED_RECORD = "unnamed"
SAME_TAG = "under this name"
SAME_MEMBER_NAMES = "with these member names"


class RecordKind(Enum):
    STRUCT = "struct"
    UNION = "union"


def record_label(kind: RecordKind, tag: str | None) -> str:
    return f"{kind.value} {tag}" if tag else f"{UNNAMED_RECORD} {kind.value}"


@dataclass(frozen=True)
class Member:
    path: tuple[str, ...]
    bit_offset: int
    bit_size: int
    bit_field: bool = False
    element_bits: int | None = None
    scalar: bool = True

    @property
    def extent(self) -> tuple[int, int, bool, int]:
        return (self.bit_offset, self.bit_size, self.bit_field, NOT_AN_ARRAY if self.element_bits is None else self.element_bits)

    @property
    def span(self) -> tuple[int, int, bool]:
        return (self.bit_offset, self.bit_size, self.bit_field)

    @property
    def named(self) -> bool:
        return bool(self.path) and all(self.path)

    def dotted(self) -> str:
        return ".".join(part or UNNAMED_MEMBER for part in self.path) or UNNAMED_MEMBER


@dataclass(frozen=True)
class Record:
    kind: RecordKind
    tag: str | None
    file: str | None
    line: int | None
    size_bits: int | None
    members: tuple[Member, ...]
    label: str
    problem: str | None = None
    defined: tuple[str | None, int | None] | None = None
    embedded: bool = False

    @property
    def identity(self) -> tuple:
        if self.tag is not None:
            return (self.kind, IDENTITY_TAG, self.tag)
        return (self.kind, IDENTITY_PLACE, self.file, self.line)

    @property
    def place(self) -> tuple[str | None, int | None]:
        return self.defined if self.defined is not None else (self.file, self.line)

    @property
    def shape(self) -> tuple[RecordKind, frozenset[str]]:
        return (self.kind, self.direct_names())

    def where(self) -> str:
        return f"{self.file}:{self.line}" if self.file else "no location"

    def extents(self) -> list[tuple[int, int, bool, int]]:
        return sorted(member.extent for member in self.members if member.scalar)

    def spans(self) -> dict[tuple[str, ...], frozenset[tuple[int, int, bool]]]:
        found: dict[tuple[str, ...], set[tuple[int, int, bool]]] = {}
        for member in self.members:
            if member.named:
                found.setdefault(member.path, set()).add(member.span)
        return {path: frozenset(spans) for path, spans in found.items()}

    def direct_names(self) -> frozenset[str]:
        return frozenset(member.path[0] for member in self.members if member.named)


@dataclass(frozen=True)
class RecordSet:
    records: tuple[Record, ...]
    typedefs: Mapping[str, Record] = field(default_factory=dict)


class LayoutFindingKind(Enum):
    DIFFERENT = "different"
    UNREADABLE = "unreadable"
    ONLY_CBMC = "only-cbmc"
    ONLY_CLANG = "only-clang"


@dataclass(frozen=True)
class LayoutFinding:
    kind: LayoutFindingKind
    record: Record
    detail: str
    typedef: str | None = None


def show_bits(bits: int | None) -> str:
    if bits is None:
        return "an unknown size"
    if bits % BITS_PER_BYTE:
        return f"{bits} bits"
    return "1 byte" if bits == BITS_PER_BYTE else f"{bits // BITS_PER_BYTE} bytes"


def _show_spans(spans: frozenset[tuple[int, int, bool]]) -> str:
    return ", ".join(f"offset {show_bits(offset)} size {show_bits(size)}" for offset, size, _ in sorted(spans))


def _named_extents(record: Record, extents: Sequence[tuple[int, int, bool, int]]) -> str:
    shown = []
    for extent in extents[:MAX_LISTED_EXTENTS]:
        owner = next((member for member in record.members if member.scalar and member.extent == extent), None)
        name = owner.dotted() if owner is not None else UNNAMED_MEMBER
        shown.append(f"{name} at offset {show_bits(extent[0])} size {show_bits(extent[1])}")
    return ", ".join(shown) or NO_EXTENTS


def _name_difference(cbmc: Record, clang: Record) -> str | None:
    ours, theirs = cbmc.direct_names(), clang.direct_names()
    if ours == theirs:
        return None
    only_cbmc = ", ".join(sorted(ours - theirs)) or NO_EXTENTS
    only_clang = ", ".join(sorted(theirs - ours)) or NO_EXTENTS
    return f"member names differ (only CBMC: {only_cbmc}; only clang: {only_clang})"


def layout_difference(cbmc: Record, clang: Record, *, strict_names: bool) -> str | None:
    if cbmc.kind is not clang.kind:
        return f"a {cbmc.kind.value} for CBMC, a {clang.kind.value} for clang"
    if cbmc.size_bits != clang.size_bits:
        return f"{show_bits(cbmc.size_bits)} for CBMC, {show_bits(clang.size_bits)} for clang"
    ours, theirs = cbmc.spans(), clang.spans()
    for path in sorted(set(ours) & set(theirs)):
        if ours[path] != theirs[path]:
            return f"member {'.'.join(path)} at {_show_spans(ours[path])} for CBMC, at {_show_spans(theirs[path])} for clang"
    left, right = cbmc.extents(), clang.extents()
    if left != right:
        only_cbmc = [extent for extent in left if extent not in right]
        only_clang = [extent for extent in right if extent not in left]
        return f"members differ (only CBMC: {_named_extents(cbmc, only_cbmc)}; only clang: {_named_extents(clang, only_clang)})"
    return _name_difference(cbmc, clang) if strict_names else None


def longest_member_before_padding(union: Record) -> tuple[str, int] | None:
    ends = [(member.bit_offset + member.bit_size, member.path[0]) for member in union.members if member.named]
    if union.kind is not RecordKind.UNION or union.size_bits is None or not ends:
        return None
    end, name = max(ends)
    return (name, end) if end < union.size_bits else None


def _grouped(records: Sequence[Record]) -> dict[tuple, list[Record]]:
    grouped: dict[tuple, list[Record]] = {}
    for record in records:
        grouped.setdefault(record.identity, []).append(record)
    return grouped


def same_records(left: Sequence[Record], right: Sequence[Record]) -> Record | None:
    theirs = _grouped(right)
    for identity, records in _grouped(left).items():
        candidates = list(theirs.pop(identity, []))
        for record in records:
            twin = next((c for c in candidates if _identical(record, c)), None)
            if twin is None:
                return record
            candidates.remove(twin)
        if candidates:
            return candidates[0]
    return next((records[0] for records in theirs.values()), None)


def _identical(left: Record, right: Record) -> bool:
    return (
        left.problem is None
        and right.problem is None
        and left.kind is right.kind
        and left.size_bits == right.size_bits
        and sorted(left.members, key=_member_order) == sorted(right.members, key=_member_order)
    )


def _member_order(member: Member) -> tuple:
    return (member.path, member.extent, member.scalar)


@dataclass
class _Comparison:
    is_project: Callable[[Record], bool]
    findings: list[LayoutFinding] = field(default_factory=list)
    reported: set[int] = field(default_factory=set)
    place_paired: set[int] = field(default_factory=set)

    def add(self, kind: LayoutFindingKind, record: Record, detail: str, typedef: str | None = None, other: Record | None = None) -> None:
        self.findings.append(LayoutFinding(kind, record, detail, typedef))
        self.reported.update(id(involved) for involved in (record, other) if involved is not None)

    def tolerant(self, ours: list[Record], theirs: list[Record]) -> None:
        candidates = list(theirs)
        for record in ours:
            if record.problem is not None:
                self.add(LayoutFindingKind.UNREADABLE, record, f"CBMC's type cannot be read ({record.problem})")
                del candidates[:1]
            elif candidates:
                self.tolerant_pair(record, candidates)
            elif theirs:
                self.add(LayoutFindingKind.ONLY_CBMC, record, "CBMC keeps more records under this name than clang's debug info")

    def tolerant_pair(self, record: Record, candidates: list[Record]) -> None:
        unreadable = next((c for c in candidates if c.problem is not None), None)
        if unreadable is not None:
            self.add(LayoutFindingKind.UNREADABLE, record, f"clang's debug info cannot be read ({unreadable.problem})")
            candidates.remove(unreadable)
            return
        twin = next((c for c in candidates if layout_difference(record, c, strict_names=False) is None), None)
        if twin is None:
            twin = candidates[0]
            self.add(LayoutFindingKind.DIFFERENT, record, str(layout_difference(record, twin, strict_names=False)))
        candidates.remove(twin)

    def unreadable(self, ours: Sequence[Record], theirs: Sequence[Record]) -> bool:
        for record in ours:
            if record.problem is not None:
                self.add(LayoutFindingKind.UNREADABLE, record, f"CBMC's type cannot be read ({record.problem})")
        for record in theirs:
            if record.problem is not None:
                self.add(LayoutFindingKind.UNREADABLE, record, f"clang's debug info cannot be read ({record.problem})")
        return any(record.problem is not None for record in (*ours, *theirs))

    def against(self, record: Record, candidates: Sequence[Record], shared: str, typedef: str | None = None) -> None:
        if not candidates:
            self.add(LayoutFindingKind.ONLY_CLANG, record, "CBMC's symbol table has no such record")
            return
        for candidate in candidates:
            difference = layout_difference(candidate, record, strict_names=True)
            if difference is None:
                continue
            if len(candidates) > 1:
                difference += f" (CBMC keeps {len(candidates)} records {shared}; none is the only one declared at this place, so each must agree)"
            self.add(LayoutFindingKind.DIFFERENT, record, difference, typedef, candidate)
            return

    def unclaimed(self, record: Record) -> None:
        self.add(LayoutFindingKind.ONLY_CBMC, record, "clang's debug info has no such record at this place")

    def tagged(self, ours: list[Record], theirs: list[Record]) -> None:
        if not any(self.is_project(record) for record in (*ours, *theirs)):
            self.tolerant(ours, theirs)
        elif self.unreadable(ours, theirs):
            return
        elif len(ours) == 1 and len(theirs) == 1:
            self.against(theirs[0], ours, SAME_TAG)
        else:
            self.same_tag(ours, theirs)

    def same_tag(self, ours: list[Record], theirs: list[Record]) -> None:
        for record in theirs:
            here = [candidate for candidate in ours if candidate.place == record.place]
            alone = len(here) == 1 and sum(other.place == record.place for other in theirs) == 1
            if alone:
                self.against(record, here, SAME_TAG)
            elif self.is_project(record):
                self.against(record, ours, SAME_TAG)
        places = {record.place for record in theirs}
        for record in ours:
            if self.is_project(record) and record.place not in places:
                self.unclaimed(record)

    def unnamed(self, cbmc: RecordSet, clang: RecordSet) -> None:
        ours = [record for record in cbmc.records if record.tag is None]
        theirs = [record for record in clang.records if record.tag is None]
        system_ours = _grouped([record for record in ours if not self.is_project(record)])
        system_theirs = _grouped([record for record in theirs if not self.is_project(record)])
        for identity in dict.fromkeys((*system_ours, *system_theirs)):
            self.tolerant(system_ours.get(identity, []), system_theirs.get(identity, []))
        placed = [record for record in ours if self.is_project(record)]
        declared = [record for record in theirs if self.is_project(record)]
        self.unreadable(placed, declared)
        candidates = [record for record in ours if record.problem is None]
        anchors = _typedef_anchors(cbmc, clang)
        for record in declared:
            if record.problem is None:
                self.unnamed_record(record, candidates, declared, anchors.get(id(record), []))
        for record in placed:
            claimed = any(other.place == record.place and other.shape == record.shape for other in declared)
            if record.problem is None and id(record) not in self.place_paired and not claimed:
                self.unclaimed(record)

    def unnamed_record(self, record: Record, ours: list[Record], theirs: list[Record], anchors: list[tuple[str, Record]]) -> None:
        here = [candidate for candidate in ours if candidate.place == record.place]
        if len(here) == 1 and sum(other.place == record.place for other in theirs) == 1:
            self.place_paired.add(id(here[0]))
            self.against(record, here, SAME_MEMBER_NAMES)
            return
        alike = [candidate for candidate in ours if candidate.shape == record.shape]
        there = [candidate for candidate in alike if candidate.place == record.place]
        alone = len(there) == 1 and sum(other.place == record.place and other.shape == record.shape for other in theirs) == 1
        if alone:
            self.against(record, there, SAME_MEMBER_NAMES)
        for name, anchor in anchors:
            if anchor.problem is None:
                self.against(record, [anchor], SAME_MEMBER_NAMES, name)
        if not (alone or anchors or record.embedded):
            self.against(record, alike, SAME_MEMBER_NAMES)

    def typedef(self, name: str, ours: Record, theirs: Record) -> None:
        problem = ours.problem or theirs.problem
        if problem is not None:
            self.add(LayoutFindingKind.UNREADABLE, ours, f"the type cannot be read ({problem})", name)
            return
        difference = layout_difference(ours, theirs, strict_names=False)
        if difference is not None:
            self.add(LayoutFindingKind.DIFFERENT, ours, difference, name)


def _typedef_anchors(cbmc: RecordSet, clang: RecordSet) -> dict[int, list[tuple[str, Record]]]:
    anchors: dict[int, list[tuple[str, Record]]] = {}
    for name in sorted(set(cbmc.typedefs) & set(clang.typedefs)):
        anchors.setdefault(id(clang.typedefs[name]), []).append((name, cbmc.typedefs[name]))
    return anchors


def compare_layouts(cbmc: RecordSet, clang: RecordSet, is_project: Callable[[Record], bool]) -> list[LayoutFinding]:
    comparison = _Comparison(is_project)
    ours = _grouped([record for record in cbmc.records if record.tag is not None])
    theirs = _grouped([record for record in clang.records if record.tag is not None])
    for identity in dict.fromkeys((*ours, *theirs)):
        comparison.tagged(ours.get(identity, []), theirs.get(identity, []))
    comparison.unnamed(cbmc, clang)
    for name in sorted(set(cbmc.typedefs) & set(clang.typedefs)):
        if not {id(cbmc.typedefs[name]), id(clang.typedefs[name])} & comparison.reported:
            comparison.typedef(name, cbmc.typedefs[name], clang.typedefs[name])
    return comparison.findings
