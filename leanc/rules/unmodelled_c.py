from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from itertools import chain
from typing import NamedTuple

from leanc.lang.clang_ast import KIND_KEY, NAME_KEY, PLACE_KEY, TYPEDEF_DECL
from leanc.rules.clang_nodes import Unit, inner, nodes
from leanc.rules.clang_tree import BIT_FIELD_MARK, FIELD_DECL, INITIALISER_LIST, MEMBER
from leanc.rules.dropped_checks import DROPPED_CHECK, dropped_checks
from leanc.rules.evaluation_order import UNFIXED_ORDER, expressions_wp_may_order_differently
from leanc.rules.frama_c_conversions import misread_conversions
from leanc.rules.gap_kinds import GapKind
from leanc.rules.member_pointers import pointers_out_of_a_member
from leanc.rules.symbol_names import SYMBOL_NAME_RULE_ID, names_every_verifier_may_misread

__all__ = ["BIT_FIELD", "HIDDEN_TYPE", "MEMBER_POINTER", "VOLATILE_DROPPED", "UnmodelledCode", "unmodelled_code"]

POINTER_CONVERSIONS = frozenset({"NoOp", "BitCast", "PointerToIntegral"})
UNNAMED_RECORD_WORDS = frozenset({"unnamed", "anonymous"})
MAYBE_VOLATILE_RE = re.compile(r"\b(?:volatile|typeof)\b")
QUALIFIED_NAME_RE = re.compile(r"((?:\b(?:const|volatile|restrict) )*)((?:\b(?:struct|union|enum) )?\b[A-Za-z_]\w*)")
BIT_FIELD = GapKind(
    "bit-field '{}': WP gives a bit-field the whole range of its declared type, so it does not see that a value that does "
    "not fit is cut off; use a plain member and mask the value",
    rule_id="wide-bit-field",
)
HIDDEN_TYPE = GapKind(
    "this member belongs to a type that is defined inside an expression; clang's syntax tree does not show such a type, so "
    "Lean C cannot tell whether the member is a bit-field, which WP misreads; define the type on its own first",
    rule_id="hidden-type",
)
VOLATILE_DROPPED = GapKind(
    "this pointer conversion drops 'volatile': WP then takes two reads of the object to give the same value; keep the "
    "qualifier",
    rule_id="dropped-volatile",
)
MEMBER_POINTER = GapKind(
    "this pointer into a struct may leave its member: it is stored, returned, indexed or moved, here or in a function it "
    "is passed to, or it points to an element whose index is not written as a plain number below every bound of the array; "
    "WP checks it only against the whole struct and keeps the memory of each scalar type apart, so it does not see an "
    "access that runs from one member into another; index the member itself, or pass a pointer to the struct",
    rule_id="member-pointer",
)


class UnmodelledCode(NamedTuple):
    file: str
    offset: int
    problem: str
    rule_id: str


def _type_spellings(node: dict) -> str:
    spelled = node.get("type", {})
    return f"{spelled.get('qualType', '')} {spelled.get('desugaredQualType', '')}"


def _record_words(record: dict, declarations: list[dict]) -> frozenset[str]:
    if record.get(NAME_KEY):
        return frozenset({record[NAME_KEY]})
    aliases = {
        declaration[NAME_KEY]
        for declaration in declarations
        if declaration[KIND_KEY] == TYPEDEF_DECL
        and any(node.get("ownedTagDecl", {}).get("id") == record["id"] for node in nodes(declaration))
    }
    return UNNAMED_RECORD_WORDS | aliases


def _used_bit_fields(unit: Unit) -> Iterator[UnmodelledCode]:
    in_unit = list(unit.nodes())
    initialized = [re.findall(r"\w+", _type_spellings(node)) for node in in_unit if node[KIND_KEY] == INITIALISER_LIST]
    initialized_words = frozenset(chain.from_iterable(initialized))
    for record in in_unit:
        for member in inner(record):
            if member.get(BIT_FIELD_MARK) and NAME_KEY in member and (
                member.get("isReferenced") or _record_words(record, unit.declarations) & initialized_words
            ):
                yield UnmodelledCode(*member[PLACE_KEY], *BIT_FIELD.about(member[NAME_KEY]))


def _members_of_hidden_types(unit: Unit) -> Iterator[UnmodelledCode]:
    in_unit = list(unit.nodes())
    shown = {node["id"] for node in in_unit if node[KIND_KEY] == FIELD_DECL}
    for node in in_unit:
        if node[KIND_KEY] == MEMBER and node["referencedMemberDecl"] not in shown:
            yield UnmodelledCode(*node[PLACE_KEY], *HIDDEN_TYPE)


class _VolatileTypes:
    def __init__(self, unit: Unit):
        self.meanings: dict[str, set[str]] = {}
        for node in unit.nodes():
            if node[KIND_KEY] == TYPEDEF_DECL:
                self.meanings.setdefault(node[NAME_KEY], set()).add(node["type"]["qualType"])

    def _written_out(self, spelled: str) -> str:
        def meaning(match: re.Match[str]) -> str:
            qualifiers, name = match.groups()
            meanings = self.meanings.get(name, {name})
            if len(meanings) > 1:
                return "volatile "
            (text,) = meanings
            return f"{text if text == name else self._written_out(text)} {qualifiers}"

        return QUALIFIED_NAME_RE.sub(meaning, spelled)

    def levels(self, node: dict) -> list[bool]:
        pointed_to = self._written_out(node["type"]["qualType"]).split("*")[:-1]
        return [MAYBE_VOLATILE_RE.search(level) is not None for level in pointed_to]


def _dropped_volatile(unit: Unit) -> Iterator[UnmodelledCode]:
    types = _VolatileTypes(unit)
    for node in unit.nodes():
        if node.get("castKind") in POINTER_CONVERSIONS:
            before = types.levels(inner(node)[0])
            if any(before) and types.levels(node) != before:
                yield UnmodelledCode(*node[PLACE_KEY], *VOLATILE_DROPPED)


def unmodelled_code(declarations: Mapping[str, list[dict]]) -> list[UnmodelledCode]:
    units = [Unit(name, declared) for name, declared in declarations.items()]
    by_unit = chain.from_iterable(
        chain(_used_bit_fields(unit), _members_of_hidden_types(unit), _dropped_volatile(unit)) for unit in units
    )
    misread = (UnmodelledCode(*node[PLACE_KEY], *kind) for unit in units for node, kind in misread_conversions(unit))
    members = (UnmodelledCode(*node[PLACE_KEY], *MEMBER_POINTER) for node in pointers_out_of_a_member(units))
    dropped = (UnmodelledCode(*node[PLACE_KEY], *DROPPED_CHECK) for unit in units for node in dropped_checks(unit))
    unordered = (UnmodelledCode(*place, UNFIXED_ORDER, rule_id="unfixed-order") for place in expressions_wp_may_order_differently(units))
    renamed = names_every_verifier_may_misread(units)
    names = (
        UnmodelledCode(*place, f"{name}: {problem}", SYMBOL_NAME_RULE_ID)
        for problem, places in renamed.items()
        for place, name in places.items()
    )
    return sorted({*by_unit, *misread, *dropped, *unordered, *members, *names})
