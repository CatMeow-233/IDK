from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from leanc.lang.clang_ast import (
    ASM_LABEL_KIND, FUNCTION_DECL, KIND_KEY, NAME_KEY, PLACE_KEY, RECORD_DECL, STATIC_STORAGE, STORAGE_CLASS_KEY, TYPEDEF_DECL, VAR_DECL, is_constant_object,
)
from leanc.lang.c_lexer import CSource
from leanc.rules.clang_nodes import PARAMETER_DECL, REFERENCE, Unit, inner, nodes, type_text
from leanc.rules.clang_tree import ENUM_DECL, FIELD_DECL, Wrap, children, end_of_the_name, end_offset, source_offset
from leanc.rules.clang_tree import nodes as every_node
from leanc.rules.loop_sites import Insertion, annotate

__all__ = ["LoopNames", "ReadText", "names_for_loops"]

ID, START_OF_A_VALUE, NOT_THERE, UNNAMED = "id", b"=", -1, " at "
TYPE_DECLARATIONS = frozenset({RECORD_DECL, ENUM_DECL, TYPEDEF_DECL})
LOCAL_VARIABLES = frozenset({VAR_DECL, PARAMETER_DECL})
LOOPS_WITH_A_CONTRACT = frozenset({"ForStmt", "WhileStmt"})
MOVE_IT = (
    "CBMC gives every static object of {function}() any value after a loop of that function, {name} at {place} included; declare {name} at "
    "file scope"
)
RENAME_IT = (
    "{others} and {source} both have a function or an object named {name}, and CBMC mixes up its variables in the loop contracts of {source}; "
    "rename the static one"
)
AT_FILE_SCOPE = "static __typeof__({type}) {name}; "
SAME_OBJECT = ' __asm__("{name}") '
_TAG_RE = re.compile(r"(?<![\w$])(?:struct|union)\s+([A-Za-z_]\w*)(?![\w$])")
_WORD_RE, _NO_WORD_RE = re.compile(r"[A-Za-z_]\w*"), re.compile(r"\W")


@dataclass(frozen=True)
class ReadText:
    unit: Unit
    text: str
    in_clauses: frozenset[str] = frozenset()


@dataclass
class LoopNames:
    wraps: dict[str, list[Wrap]] = field(default_factory=lambda: defaultdict(list))
    renamed: dict[str, dict[str, str]] = field(default_factory=lambda: defaultdict(dict))
    tags: dict[str, dict[str, str]] = field(default_factory=lambda: defaultdict(dict))
    remedies: list[str] = field(default_factory=list)

    def with_own_tags(self, source: str, text: str) -> str:
        code, own = CSource(text).code, self.tags[source]
        ends = [(tag.end(), own[tag[1]].removeprefix(tag[1])) for tag in _TAG_RE.finditer(code) if tag[1] in own]
        return annotate(text, [Insertion(end, suffix) for end, suffix in ends])

    def as_written(self, name: str) -> str:
        return next((old for names in self.renamed.values() for old, new in names.items() if new == name), name)

    def as_checked(self, names: Collection[str]) -> frozenset[str]:
        return frozenset({new for renamed in self.renamed.values() for old, new in renamed.items() if old in names}.union(names))


def _fresh(name: str, owner: str, taken: set[str]) -> str:
    wanted = f"{name}_in_{_NO_WORD_RE.sub('_', owner)}"
    found = next(new for new in (wanted, *(f"{wanted}_{number}" for number in range(2, len(taken) + 3))) if new not in taken)
    taken.add(found)
    return found


def _looping_functions(unit: Unit) -> Iterator[tuple[str, dict]]:
    for name, function in unit.functions.items():
        if function[PLACE_KEY][0] == unit.name and any(node[KIND_KEY] in LOOPS_WITH_A_CONTRACT for node in nodes(function)):
            yield name, function


def _is_static(node: dict) -> bool:
    return node[KIND_KEY] == VAR_DECL and node.get(STORAGE_CLASS_KEY) == STATIC_STORAGE


def _has_a_label(node: dict) -> bool:
    return any(part[KIND_KEY] == ASM_LABEL_KIND for part in inner(node))


def _declared_at_file_scope(unit: Unit) -> Mapping[str, list[dict]]:
    declared: dict[str, list[dict]] = defaultdict(list)
    for node in unit.declarations:
        if node[KIND_KEY] in (FUNCTION_DECL, VAR_DECL) and NAME_KEY in node:
            declared[node[NAME_KEY]].append(node)
    return declared


def _records(unit: Unit) -> Mapping[str, list[tuple[str | None, str]]]:
    defined = (node for node in unit.declarations if node[KIND_KEY] == RECORD_DECL and NAME_KEY in node and node.get("completeDefinition"))
    return {node[NAME_KEY]: [(part.get(NAME_KEY), type_text(part)) for part in inner(node) if part[KIND_KEY] == FIELD_DECL] for node in defined}


def _private_names_of_loops(read: ReadText) -> list[str]:
    looping = {name for name, _ in _looping_functions(read.unit)}
    declared = _declared_at_file_scope(read.unit)
    return sorted(
        name for name in looping | read.in_clauses if any(node.get(STORAGE_CLASS_KEY) == STATIC_STORAGE for node in declared.get(name, ()))
    )


def _is_a_local_name(read: ReadText, name: str) -> bool:
    inside = (node for function in read.unit.functions.values() for node in nodes(function))
    return any(node[KIND_KEY] in LOCAL_VARIABLES and node.get(NAME_KEY) == name for node in inside)


def _ends_of_the_name(unit: Unit, name: str) -> set[int]:
    declarations = _declared_at_file_scope(unit)[name]
    known = {node[ID] for node in declarations}
    references = (node for part in unit.declarations for node in every_node(part, children) if node[KIND_KEY] == REFERENCE)
    return {end_of_the_name(node) for node in declarations} | {
        end_offset(node) for node in references if node["referencedDecl"].get(ID) in known
    }


def _spells(text: str, name: str, ends: Collection[int]) -> bool:
    data, spelled = text.encode("utf-8"), name.encode("utf-8")
    return all(data[:end].endswith(spelled) for end in ends)


@dataclass
class _Names:
    taken: set[str]
    found: LoopNames = field(default_factory=LoopNames)

    def move_an_object(self, read: ReadText, function: str, declared: dict, own_types: set[str | None]) -> None:
        name, spelled = declared[NAME_KEY], type_text(declared)
        begin, end = source_offset(read.unit.functions[function]), end_of_the_name(declared)
        has_a_value = "init" in declared and is_constant_object(declared) and not _has_a_label(declared)
        value = read.text.encode("utf-8").rfind(START_OF_A_VALUE, end, source_offset(inner(declared)[-1])) if has_a_value else NOT_THERE
        is_known = UNNAMED not in spelled and own_types.isdisjoint(_WORD_RE.findall(spelled))
        if not is_known or value == NOT_THERE or not _spells(read.text, name, [end]):
            file, line = declared[PLACE_KEY]
            self.found.remedies.append(MOVE_IT.format(function=function, name=name, place=f"{file}:{line}"))
            return
        new = _fresh(name, function, self.taken)
        at_file_scope = Wrap(begin, begin, "", AT_FILE_SCOPE.format(type=spelled, name=new))
        self.found.wraps[read.unit.name] += [at_file_scope, Wrap(value, value, "", SAME_OBJECT.format(name=new))]

    def move_the_objects(self, read: ReadText) -> None:
        for name, function in _looping_functions(read.unit):
            own_types = {node.get(NAME_KEY) for node in nodes(function) if node[KIND_KEY] in TYPE_DECLARATIONS}
            for declared in filter(_is_static, nodes(function)):
                self.move_an_object(read, name, declared, own_types)

    def rename(self, read: ReadText, old: str, others: Sequence[str]) -> None:
        source, ends = read.unit.name, _ends_of_the_name(read.unit, old)
        if _is_a_local_name(read, old) or not _spells(read.text, old, ends):
            self.found.remedies.append(RENAME_IT.format(others=", ".join(others), source=source, name=old))
            return
        new = _fresh(old, PurePosixPath(source).stem, self.taken)
        self.found.renamed[source][old] = new
        self.found.wraps[source] += [Wrap(end, end, "", new.removeprefix(old)) for end in ends]

    def give_own_tags(self, source: str, records: Mapping[str, Mapping[str, list]]) -> None:
        for tag, members in records[source].items():
            if any(tag in others and others[tag] != members for others in records.values()):
                self.found.tags[source][tag] = _fresh(tag, PurePosixPath(source).stem, self.taken)


def names_for_loops(units: Sequence[ReadText], harness: Unit) -> LoopNames:
    names = _Names({word for read in units for word in _WORD_RE.findall(read.text)})
    outside = _declared_at_file_scope(harness)
    records = {unit.name: _records(unit) for unit in (*(read.unit for read in units), harness)}
    declared = {read.unit.name: _declared_at_file_scope(read.unit) for read in units}
    for read in units:
        names.move_the_objects(read)
        for name in _private_names_of_loops(read):
            others = [other for other, listed in declared.items() if other != read.unit.name and name in listed]
            if others and name not in outside:
                names.rename(read, name, others)
        if any(_looping_functions(read.unit)):
            names.give_own_tags(read.unit.name, records)
    return names.found
