from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace

from leanc.rules.record_census import ListedRecord
from leanc.rules.record_layout import BITS_PER_BYTE, Member, Record, RecordKind, record_label

__all__ = [
    "DEBUG_INFO_ARGS",
    "NO_UNIT_ADDRESS_BYTES",
    "ClangRecords",
    "DwarfDumpError",
    "clang_records",
]

DEBUG_INFO_ARGS = ("--debug-info",)
DIE_RE = re.compile(r"^0x(?P<offset>[0-9a-f]{8,16}):(?P<indent> +)(?P<tag>DW_TAG_[A-Za-z0-9_]+|NULL)$")
UNIT_RE = re.compile(r"^0x[0-9a-f]{8,16}: Compile Unit: .*\baddr_size = 0x(?P<address>[0-9a-f]{1,2})\b.*$")
ATTRIBUTE_RE = re.compile(r"^ +(?P<name>DW_AT_[A-Za-z0-9_]+)\t\((?P<value>.*)$")
FILE_FORMAT_RE = re.compile(r"^.*:\tfile format (?P<format>\S+)$")
SECTION_LINE = ".debug_info contents:"
STRING_RE = re.compile(r'^"(?P<text>(?:[^"\\]|\\.)*)"$')
NUMBER_RE = re.compile(r"^(?:0x[0-9a-f]+|[0-9]+)$")
REFERENCE_RE = re.compile(r'^0x(?P<offset>[0-9a-f]{8,16})(?: "(?:[^"\\]|\\.)*")?$')
ESCAPE_RE = re.compile(r"\\(?P<code>[0-7]{3}|.)")
SIMPLE_ESCAPES = {"\\": b"\\", '"': b'"', "t": b"\t", "n": b"\n"}
OCTAL_BASE = 8
HEXADECIMAL_BASE = 16
NAME_ENCODING = "utf-8"
NAME_ERRORS = "surrogateescape"
ROOT_INDENT = 1
INDENT_STEP = 2
MAX_TYPE_DEPTH = 64
RECORD_TAGS: Mapping[str, RecordKind] = {"DW_TAG_structure_type": RecordKind.STRUCT, "DW_TAG_union_type": RecordKind.UNION}
TRANSPARENT_TAGS = frozenset(
    {"DW_TAG_typedef", "DW_TAG_const_type", "DW_TAG_volatile_type", "DW_TAG_restrict_type", "DW_TAG_atomic_type"}
)
COMPILE_UNIT_TAG = "DW_TAG_compile_unit"
TYPEDEF_TAG = "DW_TAG_typedef"
MEMBER_TAG = "DW_TAG_member"
POINTER_TAG = "DW_TAG_pointer_type"
ARRAY_TAG = "DW_TAG_array_type"
SUBRANGE_TAG = "DW_TAG_subrange_type"
ENUMERATION_TAG = "DW_TAG_enumeration_type"
ATOMIC_TAG = "DW_TAG_atomic_type"
BASE_TAG = "DW_TAG_base_type"
COMPLEX_ENCODING = "DW_ATE_complex_float"
UNPADDED_ATOMIC_TAGS = frozenset({BASE_TAG, POINTER_TAG, ENUMERATION_TAG})
ENUMERATION_KEYWORD = "enum"
BOUND_ATTRIBUTES = ("DW_AT_count", "DW_AT_upper_bound")
NULL_ENTRY = "NULL"
QUOTE = '"'
FILE_SCOPE_DEPTH = 1
NO_UNIT_ADDRESS_BYTES = 0


class DwarfDumpError(ValueError):
    pass


class _Unreadable(ValueError):
    pass


@dataclass
class _Die:
    offset: int
    tag: str
    depth: int
    attributes: dict[str, str] = field(default_factory=dict)
    children: list["_Die"] = field(default_factory=list)


@dataclass(frozen=True)
class ClangRecords:
    records: tuple[Record, ...]
    typedefs: Mapping[str, Record]
    tags: Mapping[str, Record]
    comp_dir: str | None
    unit_name: str | None
    objects: Mapping[str, str | None] = field(default_factory=dict)
    padded_atomics: tuple[str, ...] = ()
    listed: tuple[ListedRecord, ...] = ()
    object_format: str = ""
    address_bytes: int = NO_UNIT_ADDRESS_BYTES

    @property
    def has_unit(self) -> bool:
        return self.comp_dir is not None


@dataclass
class _Reader:
    dies: dict[int, _Die] = field(default_factory=dict)
    stack: list[_Die] = field(default_factory=list)
    current: _Die | None = None
    in_value: bool = False
    units: int = 0
    sections: int = 0
    formats: int = 0
    object_format: str = ""
    address_bytes: int = NO_UNIT_ADDRESS_BYTES
    last_offset: int = -1

    def line(self, number: int, line: str) -> None:
        if not line:
            self.in_value = False
            return
        if line.startswith(" "):
            self.indented(number, line)
            return
        self.in_value = False
        die = DIE_RE.match(line)
        if die is not None:
            self.die(number, int(die["offset"], HEXADECIMAL_BASE), len(die["indent"]), die["tag"])
            return
        unit = UNIT_RE.match(line)
        if unit is not None:
            self.units += 1
            self.address_bytes = int(unit["address"], HEXADECIMAL_BASE)
            return
        if line == SECTION_LINE:
            self.sections += 1
            return
        file_format = FILE_FORMAT_RE.match(line)
        if file_format is None:
            raise DwarfDumpError(f"line {number} of the debug info dump has an unknown shape")
        self.formats += 1
        self.object_format = file_format["format"]

    def indented(self, number: int, line: str) -> None:
        attribute = ATTRIBUTE_RE.match(line)
        if attribute is None:
            if not self.in_value:
                raise DwarfDumpError(f"line {number} of the debug info dump has an unknown shape")
            return
        if self.current is None:
            raise DwarfDumpError(f"line {number} of the debug info dump has an attribute outside an entry")
        if attribute["name"] in self.current.attributes:
            raise DwarfDumpError(f"line {number} of the debug info dump repeats {attribute['name']}")
        value = attribute["value"]
        self.in_value = True
        self.current.attributes[attribute["name"]] = value[:-1] if value.endswith(")") else value

    def die(self, number: int, offset: int, indent: int, tag: str) -> None:
        if offset <= self.last_offset:
            raise DwarfDumpError(f"line {number} of the debug info dump goes back to offset {offset:#x}")
        if (indent - ROOT_INDENT) % INDENT_STEP:
            raise DwarfDumpError(f"line {number} of the debug info dump has an unknown indentation")
        self.last_offset = offset
        self.current = None
        if tag == NULL_ENTRY:
            return
        depth = (indent - ROOT_INDENT) // INDENT_STEP
        die = _Die(offset, tag, depth)
        self.dies[offset] = die
        while self.stack and self.stack[-1].depth >= depth:
            self.stack.pop()
        if self.stack:
            if self.stack[-1].depth != depth - 1:
                raise DwarfDumpError(f"line {number} of the debug info dump skips a nesting level")
            self.stack[-1].children.append(die)
        elif depth:
            raise DwarfDumpError(f"line {number} of the debug info dump starts below the top level")
        self.stack.append(die)
        self.current = die


def _read(text: str) -> _Reader:
    reader = _Reader()
    for number, line in enumerate(text.split("\n"), 1):
        reader.line(number, line)
    return reader


def _number(text: str) -> int:
    if NUMBER_RE.match(text) is None:
        raise _Unreadable(f"{text[:40]!r} is not a number")
    return int(text, 0)


def _unescaped(match: re.Match[str]) -> bytes:
    code = match["code"]
    if len(code) > 1:
        return bytes([int(code, OCTAL_BASE) & 0xFF])
    return SIMPLE_ESCAPES.get(code, code.encode(NAME_ENCODING, NAME_ERRORS))


def _string(text: str) -> str:
    quoted = STRING_RE.match(text)
    if quoted is None:
        raise _Unreadable(f"{text[:40]!r} is not a quoted string")
    pieces: list[bytes] = []
    position = 0
    for escape in ESCAPE_RE.finditer(quoted["text"]):
        pieces.append(quoted["text"][position : escape.start()].encode(NAME_ENCODING, NAME_ERRORS))
        pieces.append(_unescaped(escape))
        position = escape.end()
    pieces.append(quoted["text"][position:].encode(NAME_ENCODING, NAME_ERRORS))
    return b"".join(pieces).decode(NAME_ENCODING, NAME_ERRORS)


@dataclass
class _Types:
    dies: dict[int, _Die]
    address_bytes: int
    embedded: set[int] = field(default_factory=set)

    def target(self, die: _Die) -> _Die | None:
        if "DW_AT_type" not in die.attributes:
            return None
        reference = REFERENCE_RE.match(die.attributes["DW_AT_type"])
        target = self.dies.get(int(reference["offset"], HEXADECIMAL_BASE)) if reference else None
        if target is None:
            raise _Unreadable("a type reference that names no entry")
        return target

    def typed(self, die: _Die) -> _Die:
        target = self.target(die)
        if target is None:
            raise _Unreadable(f"{die.tag} of type void")
        return target

    def resolved(self, die: _Die | None) -> _Die | None:
        for _ in range(MAX_TYPE_DEPTH):
            if die is None or die.tag not in TRANSPARENT_TAGS:
                return die
            die = self.target(die)
        raise _Unreadable("a type chain that is too long")

    def complete(self, die: _Die | None) -> _Die:
        resolved = self.resolved(die)
        if resolved is None:
            raise _Unreadable("the type void")
        return resolved

    def byte_size(self, die: _Die, depth: int = 0) -> int:
        if depth > MAX_TYPE_DEPTH:
            raise _Unreadable("types nested too deep")
        die = self.complete(die)
        if "DW_AT_declaration" in die.attributes:
            raise _Unreadable("an incomplete type")
        if "DW_AT_byte_size" in die.attributes:
            return _number(die.attributes["DW_AT_byte_size"])
        if die.tag == POINTER_TAG:
            return self.address_bytes
        if die.tag == ARRAY_TAG:
            return self.count(die) * self.byte_size(self.typed(die), depth + 1)
        raise _Unreadable(f"{die.tag} without a size")

    def is_object(self, die: _Die | None, depth: int = 0) -> bool:
        if depth > MAX_TYPE_DEPTH:
            raise _Unreadable("types nested too deep")
        die = self.resolved(die)
        if die is None or "DW_AT_declaration" in die.attributes:
            return False
        if die.tag != ARRAY_TAG:
            return die.tag == POINTER_TAG or "DW_AT_byte_size" in die.attributes
        ranges = [child for child in die.children if child.tag == SUBRANGE_TAG]
        bounded = bool(ranges) and all(any(name in child.attributes for name in BOUND_ATTRIBUTES) for child in ranges)
        return bounded and self.is_object(self.target(die), depth + 1)

    @staticmethod
    def count(die: _Die) -> int:
        ranges = [child for child in die.children if child.tag == SUBRANGE_TAG]
        if not ranges:
            raise _Unreadable("an array without a subrange")
        total = 1
        for child in ranges:
            if "DW_AT_count" in child.attributes:
                total *= _number(child.attributes["DW_AT_count"])
            elif "DW_AT_upper_bound" in child.attributes:
                total *= _number(child.attributes["DW_AT_upper_bound"]) + 1
            else:
                total = 0
        return total

    def element_bits(self, die: _Die) -> int | None:
        element = None
        for _ in range(MAX_TYPE_DEPTH):
            if die.tag != ARRAY_TAG:
                return element
            die = self.complete(self.typed(die))
            element = self.byte_size(die) * BITS_PER_BYTE
        raise _Unreadable("arrays nested too deep")

    def members(self, die: _Die, base: int, path: tuple[str, ...], depth: int = 0) -> list[Member]:
        if depth > MAX_TYPE_DEPTH:
            raise _Unreadable("records nested too deep")
        union = RECORD_TAGS[die.tag] is RecordKind.UNION
        found: list[Member] = []
        for child in die.children:
            if child.tag != MEMBER_TAG:
                continue
            name = _string(child.attributes["DW_AT_name"]) if "DW_AT_name" in child.attributes else ""
            if "DW_AT_bit_size" in child.attributes:
                found.append(self.bit_field(child, base, (*path, name)))
                continue
            location = child.attributes.get("DW_AT_data_member_location")
            if location is None and not union:
                raise _Unreadable(f"member {name!r} without a location")
            offset = base + (_number(location) * BITS_PER_BYTE if location is not None else 0)
            target = self.complete(self.typed(child))
            size = self.byte_size(target) * BITS_PER_BYTE
            if target.tag in RECORD_TAGS:
                self.embedded.add(target.offset)
                member_path = (*path, name) if name else path
                if name:
                    found.append(Member(member_path, offset, size, scalar=False))
                found.extend(self.members(target, offset, member_path, depth + 1))
            else:
                found.append(Member((*path, name), offset, size, element_bits=self.element_bits(target)))
        return found

    def padded_atomic(self, die: _Die) -> str | None:
        target = self.resolved(die)
        if target is None:
            return "void"
        if target.tag in RECORD_TAGS:
            tag = _string(target.attributes["DW_AT_name"]) if "DW_AT_name" in target.attributes else None
            return record_label(RECORD_TAGS[target.tag], tag)
        if target.tag not in UNPADDED_ATOMIC_TAGS or target.attributes.get("DW_AT_encoding") == COMPLEX_ENCODING:
            name = _string(target.attributes["DW_AT_name"]) if "DW_AT_name" in target.attributes else target.tag
            return f"the type {name}"
        return None

    @staticmethod
    def bit_field(child: _Die, base: int, path: tuple[str, ...]) -> Member:
        if "DW_AT_data_bit_offset" not in child.attributes:
            raise _Unreadable("a bit-field without DW_AT_data_bit_offset")
        offset = base + _number(child.attributes["DW_AT_data_bit_offset"])
        return Member(path, offset, _number(child.attributes["DW_AT_bit_size"]), bit_field=True)


def _raw_string(text: str) -> str:
    if len(text) < len(QUOTE) * 2 or not (text.startswith(QUOTE) and text.endswith(QUOTE)):
        raise _Unreadable(f"{text[:40]!r} is not a quoted file name")
    return text[len(QUOTE) : -len(QUOTE)]


def _file(die: _Die, comp_dir: str) -> str | None:
    if "DW_AT_decl_file" not in die.attributes:
        return None
    return os.path.normpath(os.path.join(comp_dir, _raw_string(die.attributes["DW_AT_decl_file"])))


def _record(die: _Die, types: _Types, comp_dir: str) -> Record:
    kind = RECORD_TAGS[die.tag]
    tag: str | None = None
    file: str | None = None
    line: int | None = None
    size: int | None = None
    members: tuple[Member, ...] = ()
    problem: str | None = None
    try:
        tag = _string(die.attributes["DW_AT_name"]) if "DW_AT_name" in die.attributes else None
        file = _file(die, comp_dir)
        line = _number(die.attributes["DW_AT_decl_line"]) if "DW_AT_decl_line" in die.attributes else None
        size = types.byte_size(die) * BITS_PER_BYTE
        members = tuple(types.members(die, 0, ()))
    except _Unreadable as unreadable:
        problem = str(unreadable)
    return Record(kind, tag, file, line, size, members, record_label(kind, tag), problem)


def _unit(reader: _Reader) -> _Die:
    units = [die for die in reader.dies.values() if die.depth == 0]
    if reader.units != 1 or len(units) != 1 or units[0].tag != COMPILE_UNIT_TAG:
        raise DwarfDumpError(f"the debug info dump holds {reader.units} unit header(s) and {len(units)} top-level entries, not one compile unit")
    if not reader.address_bytes:
        raise DwarfDumpError("the debug info dump names no address size")
    return units[0]


def _unit_string(unit: _Die, attribute: str) -> str:
    try:
        return _string(unit.attributes.get(attribute, ""))
    except _Unreadable as unreadable:
        raise DwarfDumpError(f"the compile unit has no readable {attribute} ({unreadable})") from unreadable


def clang_records(dump: str) -> ClangRecords:
    reader = _read(dump)
    if reader.sections != 1 or reader.formats != 1:
        raise DwarfDumpError(f"the debug info dump holds {reader.formats} file header(s) and {reader.sections} debug info section(s), not one of each")
    if not reader.units and not reader.dies:
        return ClangRecords((), {}, {}, None, None, object_format=reader.object_format)
    unit = _unit(reader)
    comp_dir = _unit_string(unit, "DW_AT_comp_dir")
    types = _Types(reader.dies, reader.address_bytes)
    by_offset: dict[int, Record] = {}
    file_scope: list[int] = []
    for die in reader.dies.values():
        if die.tag in RECORD_TAGS and "DW_AT_declaration" not in die.attributes:
            by_offset[die.offset] = _record(die, types, comp_dir)
            if die.depth == FILE_SCOPE_DEPTH:
                file_scope.append(die.offset)
    for offset in types.embedded & set(by_offset):
        by_offset[offset] = replace(by_offset[offset], embedded=True)
    tags: dict[str, Record] = {}
    for offset in file_scope:
        record = by_offset[offset]
        if record.tag is not None:
            tags.setdefault(f"{record.kind.value} {record.tag}", record)
    typedefs: dict[str, Record] = {}
    objects: dict[str, str | None] = {}
    for die in reader.dies.values():
        if die.depth != FILE_SCOPE_DEPTH or die.tag not in (TYPEDEF_TAG, ENUMERATION_TAG):
            continue
        try:
            name = _string(die.attributes.get("DW_AT_name", "")) if "DW_AT_name" in die.attributes else None
            target = types.resolved(die)
            if die.tag == TYPEDEF_TAG and name is not None and target is not None and target.offset in by_offset:
                typedefs.setdefault(name, by_offset[target.offset])
            elif name is not None and types.is_object(die):
                spelled = name if die.tag == TYPEDEF_TAG else f"{ENUMERATION_KEYWORD} {name}"
                objects.setdefault(spelled, _file(die, comp_dir))
        except _Unreadable as unreadable:
            raise DwarfDumpError(f"a file-scope {die.tag} cannot be read ({unreadable})") from unreadable
    name = _unit_string(unit, "DW_AT_name")
    listed = _listed(reader, types, by_offset)
    return ClangRecords(
        tuple(by_offset.values()),
        typedefs,
        tags,
        comp_dir,
        name,
        objects,
        _padded_atomics(reader, types),
        listed,
        reader.object_format,
        reader.address_bytes,
    )


def _listed(reader: _Reader, types: _Types, by_offset: Mapping[int, Record]) -> tuple[ListedRecord, ...]:
    names: dict[int, set[str]] = {}
    for die in reader.dies.values():
        if die.tag != TYPEDEF_TAG or "DW_AT_name" not in die.attributes:
            continue
        try:
            target = types.target(die)
            if target is not None and target.offset in by_offset:
                names.setdefault(target.offset, set()).add(_string(die.attributes["DW_AT_name"]))
        except _Unreadable as unreadable:
            raise DwarfDumpError(f"a {TYPEDEF_TAG} cannot be read ({unreadable})") from unreadable
    return tuple(
        ListedRecord(record.kind, record.tag, record.line, frozenset(names.get(offset, ()))) for offset, record in by_offset.items()
    )


def _padded_atomics(reader: _Reader, types: _Types) -> tuple[str, ...]:
    padded: dict[str, None] = {}
    for die in reader.dies.values():
        if die.tag != ATOMIC_TAG:
            continue
        try:
            label = types.padded_atomic(die)
        except _Unreadable as unreadable:
            raise DwarfDumpError(f"a {ATOMIC_TAG} cannot be read ({unreadable})") from unreadable
        if label is not None:
            padded[label] = None
    return tuple(padded)
