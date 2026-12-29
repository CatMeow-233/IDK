from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from leanc.lang.clang_ast import (
    ASM_LABEL_KIND, FUNCTION_DECL, KIND_KEY, NAME_KEY, PLACE_KEY, RECORD_DECL, STATIC_STORAGE, STORAGE_CLASS_KEY, TYPEDEF_DECL, VAR_DECL, is_constant_object,
)
from leanc.lang.c_lexer import CSource
from leanc.rules.clang_nodes import PARAMETER_DECL, REFERENCE, Unit, inner, nodes, type_text
from leanc.rules.clang_tree import ENUM_DECL, Wrap, children, end_of_the_name, end_offset, source_offset
from leanc.rules.clang_tree import nodes as every_node
from leanc.rules.loop_sites import Insertion, annotate

__all__ = ["LoopNames", "ReadText", "names_for_loops"]

ID, START_OF_A_VALUE, NOT_THERE, UNNAMED, TAG, DECLARATION = "id", b"=", -1, " at ", "tag-", "Decl"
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
TWO_MEANINGS = (
    "{source} and another file use the type name {name} for two types, and goto-instrument 5.95.1 cannot keep them apart in the loop contracts "
    "of {source}; rename the type in one of the files"
)
AT_FILE_SCOPE = "static __typeof__({type}) {name}; "
SAME_OBJECT = ' __asm__("{name}") '
BYTE_BY_BYTE, RESULT_OF_A_CALL = "latin-1", "return_value_"
_ATTRIBUTE = r"__attribute__\s*\(\((?:[^()]|\([^()]*\))*\)\)\s*"
_SPELLED_NAME_RE = re.compile(
    rf"(?:(?P<member>\.|->)\s*|(?<![\w$])(?P<tag>struct|union|enum)(?![\w$])\s*(?:{_ATTRIBUTE})*)?(?<![\w$])(?P<name>[A-Za-z_]\w*)(?![\w$])"
)
_WORD_RE, _NO_WORD_RE = re.compile(r"[A-Za-z_]\w*"), re.compile(r"\W")
_NAME_OF_THE_FUNCTION_RE = re.compile(r"(?<![\w$])__(?:func|FUNCTION|PRETTY_FUNCTION)__(?![\w$])")


@dataclass(frozen=True)
class ReadText:
    unit: Unit
    text: str
    in_clauses: frozenset[str] = frozenset()

    @property
    def code(self) -> str:
        return CSource(self.text.encode("utf-8").decode(BYTE_BY_BYTE)).code_nodirectives


@dataclass
class LoopNames:
    wraps: dict[str, list[Wrap]] = field(default_factory=lambda: defaultdict(list))
    renamed: dict[str, dict[str, str]] = field(default_factory=lambda: defaultdict(dict))
    types: dict[str, dict[str, str]] = field(default_factory=dict)
    names_of_types_only: dict[str, frozenset[str]] = field(default_factory=dict)
    types_in_conflict: dict[str, None] = field(default_factory=dict)
    remedies: list[str] = field(default_factory=list)
    written: dict[str, str] = field(default_factory=dict)
    taken: set[str] = field(default_factory=set)

    def fresh(self, name: str, owner: str) -> str:
        wanted = f"{name}_in_{_NO_WORD_RE.sub('_', owner)}"
        found = next(new for new in (wanted, *(f"{wanted}_{number}" for number in range(2, len(self.taken) + 3))) if new not in self.taken)
        self.taken.add(found)
        self.written[found] = name
        return found

    def give_own_types(self, source: str, types: Iterable[str]) -> None:
        spelled = {name: name.removeprefix(TAG) for name in types if _WORD_RE.fullmatch(name.removeprefix(TAG))}
        only_types = self.names_of_types_only.get(source, frozenset())
        unclear = {name for name, word in spelled.items() if name == word and name not in only_types}
        self.types_in_conflict |= dict.fromkeys(TWO_MEANINGS.format(source=source, name=name) for name in sorted(unclear))
        own = {name: self.fresh(spelled[name], PurePosixPath(source).stem) for name in sorted(spelled.keys() - unclear)}
        self.types.update({source: own} if own else {})

    def with_own_types(self, source: str, text: str) -> str:
        return _with_own_names(text, self.types.get(source, {}))

    def in_a_copy(self, source: str, copied: str) -> str:
        return _with_own_names(copied, self.renamed.get(source, {}))

    def as_written(self, text: str) -> str:
        if not self.written:
            return text
        new_names = rf"(?<![\w$])({RESULT_OF_A_CALL})?({'|'.join(self.written)})(?!\w)"
        return re.sub(new_names, lambda new: f"{new[1] or ''}{self.written[new[2]]}", text)

    def as_checked(self, names: Collection[str]) -> frozenset[str]:
        return frozenset({new for renamed in self.renamed.values() for old, new in renamed.items() if old in names}.union(names))


def _with_own_names(text: str, own: Mapping[str, str]) -> str:
    if not own:
        return text
    found = ((name, _name_of_a_type(name)) for name in _SPELLED_NAME_RE.finditer(CSource(text).code))
    return annotate(text, [Insertion(name.end(), own[key].removeprefix(name["name"])) for name, key in found if key in own])


def _name_of_a_type(name: re.Match[str]) -> str | None:
    return None if name["member"] else TAG + name["name"] if name["tag"] else name["name"]


def _names_of_types_only(unit: Unit) -> frozenset[str]:
    named = [node for part in unit.declarations for node in every_node(part, children) if NAME_KEY in node and node[KIND_KEY].endswith(DECLARATION)]
    others = {node[NAME_KEY] for node in named if node[KIND_KEY] not in TYPE_DECLARATIONS}
    return frozenset(node[NAME_KEY] for node in named if node[KIND_KEY] == TYPEDEF_DECL) - others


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


def _is_spelled_elsewhere(read: ReadText, name: str, ends: Collection[int]) -> bool:
    every = (node for part in read.unit.declarations for node in every_node(part, children) if node.get(NAME_KEY) == name)
    declared = {end_of_the_name(node) for node in every if "offset" in (node.get("loc") or {})}
    words = (word for word in _SPELLED_NAME_RE.finditer(read.code) if _name_of_a_type(word) == name)
    return any(word.end() not in declared.union(ends) for word in words)


def _holds_its_own_name(read: ReadText, name: str) -> bool:
    function = read.unit.functions.get(name)
    return function is not None and _NAME_OF_THE_FUNCTION_RE.search(read.code, source_offset(function), end_offset(function)) is not None


@dataclass
class _Names:
    found: LoopNames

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
        new = self.found.fresh(name, function)
        at_file_scope = Wrap(begin, begin, "", AT_FILE_SCOPE.format(type=spelled, name=new))
        self.found.wraps[read.unit.name] += [at_file_scope, Wrap(value, value, "", SAME_OBJECT.format(name=new))]

    def move_the_objects(self, read: ReadText) -> None:
        for name, function in _looping_functions(read.unit):
            own_types = {node.get(NAME_KEY) for node in nodes(function) if node[KIND_KEY] in TYPE_DECLARATIONS}
            for declared in filter(_is_static, nodes(function)):
                self.move_an_object(read, name, declared, own_types)

    def rename(self, read: ReadText, old: str, others: Sequence[str]) -> None:
        source, ends = read.unit.name, _ends_of_the_name(read.unit, old)
        is_known = _spells(read.text, old, ends) and not _is_spelled_elsewhere(read, old, ends)
        if not is_known or _is_a_local_name(read, old) or _holds_its_own_name(read, old):
            self.found.remedies.append(RENAME_IT.format(others=", ".join(others), source=source, name=old))
            return
        new = self.found.fresh(old, PurePosixPath(source).stem)
        self.found.renamed[source][old] = new
        self.found.wraps[source] += [Wrap(end, end, "", new.removeprefix(old)) for end in ends]


def names_for_loops(units: Sequence[ReadText], harness: Unit, other_words: str = "") -> LoopNames:
    names = _Names(LoopNames(taken={word for text in (other_words, *(read.text for read in units)) for word in _WORD_RE.findall(text)}))
    outside = _declared_at_file_scope(harness)
    declared = {read.unit.name: _declared_at_file_scope(read.unit) for read in units}
    for read in units:
        names.found.names_of_types_only[read.unit.name] = _names_of_types_only(read.unit)
        names.move_the_objects(read)
        for name in _private_names_of_loops(read):
            others = [other for other, listed in declared.items() if other != read.unit.name and name in listed]
            if others and name not in outside:
                names.rename(read, name, others)
    return names.found
