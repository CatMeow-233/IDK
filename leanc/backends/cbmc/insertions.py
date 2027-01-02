from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, fields, replace
from enum import Enum
from itertools import chain
from typing import NamedTuple

from leanc.rules.address_reads import AddressRead
from leanc.rules.array_flows import copies_a_text_unseen
from leanc.rules.byte_flows import bytes_reach_a_truth_value
from leanc.rules.clang_tree import RefusedCode, Wrap, shortened, wrapped
from leanc.rules.constant_objects import ConstantObjects
from leanc.rules.enum_operands import EnumRewrite
from leanc.rules.inserted_checks import COMMENT_START
from leanc.rules.member_arrays import PointerAccess, may_be_one_kind
from leanc.rules.pointer_parts import WatchedCode
from leanc.rules.pointer_stores import PointerStore
from leanc.rules.store_places import StoredPlaces
from leanc.rules.truth_values import TruthValueChecks
from leanc.rules.union_arrays import UnionTexts
from leanc.rules.union_owners import UnionOwners
from leanc.rules.variable_arguments import ArgumentsOfAnyType
from leanc.rules.writable_literals import LiteralWrite

__all__ = ["CROSSING", "Insertions", "Layer", "PointerCheckedText", "PointerChecks", "WholeProgram"]

CROSSING = "Lean C cannot insert {one} and {other} at `{code}`, because each would end inside the other; write this code in several statements"


class Layer(NamedTuple):
    what: str
    wraps: tuple[Wrap, ...]


def _text_with(layers: Iterable[Layer], text: str, in_a_copy: Callable[[str], str] | None = None) -> str:
    wraps = chain.from_iterable(layer.wraps for layer in layers)
    if in_a_copy is not None:
        wraps = (Wrap(wrap.begin, wrap.end, in_a_copy(wrap.opening), in_a_copy(wrap.closing)) for wrap in wraps)
    return wrapped(text, wraps)


def _ends_in_front_of(outer: Wrap, wrap: Wrap) -> bool:
    is_written_into_the_comment = outer.opening == COMMENT_START and wrap.end == outer.end and wrap.closing
    return outer.end <= wrap.begin and not is_written_into_the_comment


def _is_lost_in(taken_out: Wrap, wrap: Wrap) -> bool:
    is_in_front_of_it = wrap.end == taken_out.begin and not wrap.opening
    return taken_out.opening == COMMENT_START and not is_in_front_of_it


def _refuse_crossings(layers: Iterable[Layer], text: str) -> None:
    inserted: dict[Wrap, str] = {}
    for layer in layers:
        inserted |= dict.fromkeys((wrap for wrap in layer.wraps if wrap not in inserted), layer.what)
    still_open: list[tuple[Wrap, str]] = []
    for wrap, what in sorted(inserted.items(), key=lambda found: (found[0].begin, -found[0].end)):
        while still_open and _ends_in_front_of(still_open[-1][0], wrap):
            still_open.pop()
        if still_open and (still_open[-1][0].end < wrap.end or _is_lost_in(still_open[-1][0], wrap)):
            outer, other = still_open[-1]
            code = text.encode("utf-8")[outer.begin : max(outer.end, wrap.end)].decode("utf-8", "replace")
            raise RefusedCode(CROSSING.format(one=other, other=what, code=shortened(code)), outer.begin)
        if wrap.begin < wrap.end:
            still_open.append((wrap, what))


def _in_parentheses(checks: tuple[Wrap, ...]) -> tuple[Wrap, ...]:
    return tuple(Wrap(check.begin, check.end, "(", ")") for check in checks if check.opening != COMMENT_START)


@dataclass(frozen=True)
class WholeProgram:
    member_arrays: frozenset[str] = frozenset()
    literals: frozenset[str] = frozenset()
    writers_used_as_values: frozenset[str] = frozenset()
    truth_values_behind_pointers: frozenset[str] = frozenset()
    byte_flows: frozenset[str] = frozenset()
    flows_behind_const: frozenset[str] = frozenset()
    lost_const: frozenset[str] = frozenset()
    truth_value_holders: frozenset[str] = frozenset()
    order_checks: frozenset[str] = frozenset()
    array_flows: frozenset[str] = frozenset()
    array_lengths: frozenset[str] = frozenset()
    unions_with_pointers: frozenset[str] = frozenset()
    unions_that_start_open: frozenset[str] = frozenset()
    function_calls: frozenset[str] = frozenset()
    owners_of_unions: frozenset[str] = frozenset()
    objects_that_change_unseen: frozenset[str] = frozenset()
    address_reads: frozenset[str] = frozenset()
    moved_elements: frozenset[str] = frozenset()

    def __or__(self, other: WholeProgram) -> WholeProgram:
        return WholeProgram(*(getattr(self, part.name) | getattr(other, part.name) for part in fields(self)))

    @property
    def bytes_in_truth_values(self) -> bool:
        flows = self.byte_flows | self.flows_behind_const if self.lost_const else self.byte_flows
        return bytes_reach_a_truth_value(flows, self.truth_value_holders)

    @property
    def every_text_is_seen(self) -> bool:
        return not copies_a_text_unseen(self.array_flows)

    @property
    def union_owners(self) -> UnionOwners:
        return UnionOwners(self.unions_that_start_open, self.function_calls, self.owners_of_unions)

    @property
    def names_pointers_in_unions(self) -> bool:
        return bool(self.unions_with_pointers) and self.union_owners.leave_the_names


class PointerChecks(Enum):
    NONE = "mandatory_checks"
    EVERY_ACCESS = "mandatory_checks_pointers"
    COPIED_POINTERS = "mandatory_checks_copied_pointers"
    COPIED_BESIDE_AN_OPEN_POINTER = "copied beside an open pointer"
    WITHOUT_OFFSETS = "without offsets"

    @property
    def are_made(self) -> bool:
        return self is not PointerChecks.NONE

    @property
    def in_the_text(self) -> PointerChecks:
        return self if self in (PointerChecks.NONE, PointerChecks.EVERY_ACCESS) else PointerChecks.COPIED_POINTERS

    @property
    def include_comparisons(self) -> bool:
        return self.in_the_text is PointerChecks.COPIED_POINTERS

    @property
    def keep_null(self) -> bool:
        return self in (PointerChecks.COPIED_POINTERS, PointerChecks.WITHOUT_OFFSETS)


@dataclass(frozen=True)
class PointerCheckedText:
    pointers: tuple[Wrap, ...]
    mandatory: tuple[Wrap, ...]


@dataclass(frozen=True)
class Insertions:
    rewrite: EnumRewrite = EnumRewrite((), ())
    held: tuple[Wrap, ...] = ()
    mandatory: tuple[Wrap, ...] = ()
    optional: tuple[Wrap, ...] = ()
    truth_values: TruthValueChecks = TruthValueChecks()
    enum_reads: tuple[Wrap, ...] = ()
    statements: tuple[Wrap, ...] = ()
    accesses: tuple[PointerAccess, ...] = ()
    literal_writes: tuple[LiteralWrite, ...] = ()
    constants: ConstantObjects = ConstantObjects()
    pointers: PointerCheckedText | None = None
    copied_pointers: PointerCheckedText | None = None
    order: tuple[Wrap, ...] = ()
    stores: tuple[PointerStore, ...] = ()
    hidden_places: tuple[Wrap, ...] = ()
    named_arrays: tuple[Wrap, ...] = ()
    pointed_elements: tuple[Wrap, ...] = ()
    array_flows: frozenset[str] = frozenset()
    unions: UnionTexts = UnionTexts()
    steps: tuple[Wrap, ...] = ()
    address_reads: tuple[AddressRead, ...] = ()
    arguments: ArgumentsOfAnyType = ArgumentsOfAnyType()
    numbers: tuple[Wrap, ...] = ()
    looks: tuple[Wrap, ...] = ()
    stored_places: StoredPlaces = StoredPlaces()
    loop_names: tuple[Wrap, ...] = ()
    in_a_copy: Callable[[str], str] | None = None
    ends: tuple[Wrap, ...] = ()
    watched: WatchedCode = WatchedCode()

    def beside_a_refused_unit(self) -> Insertions:
        return replace(self, unions=UnionTexts(), arguments=self.arguments.unmarked)

    def with_pointer_checks(self, asked: PointerChecks) -> Insertions | None:
        if not asked.are_made:
            return self
        checks = self.copied_pointers if asked.include_comparisons else self.pointers
        return checks and replace(self, mandatory=checks.mandatory, statements=(*self.statements, *checks.pointers))

    @property
    def for_clang(self) -> EnumRewrite:
        operations = (*self.ends, *self.arguments.passed, *self.held, *self.optional, *self.mandatory, *self.arguments.read)
        around = _in_parentheses((*operations, *self.named_arrays, *self.pointed_elements))
        inside = _in_parentheses((*chain(*self.truth_values), *self.enum_reads))
        return replace(self.rewrite, operands=(*around, *self.rewrite.operands, *inside))

    def layers(self, program: WholeProgram, *, with_optional_checks: bool = True) -> tuple[Layer, ...]:
        return (
            Layer("the note of a value", self.watched.values),
            Layer("the check of a run that ends with a failure", self.ends),
            Layer("the union around a member, or the braces around a value", tuple(self.unions.beside(program.union_owners))),
            Layer("the kind of an argument behind the list of parameters", self.arguments.passed),
            Layer("a number that a run of the compiled program is compared with", self.looks),
            Layer("the variable of a pointer that is called or of a value that a recursive call passes", self.held),
            Layer("a check that the spec asks for", self.optional if with_optional_checks else ()),
            Layer("a checked or corrected operation", (*self.mandatory, *self.arguments.read)),
            Layer("a written conversion", self.rewrite.operands),
            Layer("the check of a truth value", self._truth_values(program)),
            Layer("the check of an enum value", self.enum_reads if with_optional_checks else ()),
            Layer("the check of an open order", self.order),
            Layer("a statement, a declaration or the check of a pointer", self.statements),
            Layer("the list of the const objects", self.constants.pointers),
            Layer("the check of a write to a literal", tuple(self._written_literals(program))),
            Layer("an exact store", self.hidden_places),
            Layer("the end of the object behind a store", tuple(self.stored_places.beside(program.member_arrays, program.moved_elements)) if with_optional_checks else ()),
            Layer("the check of an array", (*self.named_arrays, *self.pointed_elements)),
            Layer("the name of a member array", tuple(self._exact_accesses(program))),
            Layer("the note of a store or of a pointer that is read", self.watched.places),
            Layer("a step written as an assignment", self.steps),
            Layer("the value of a macro of <math.h>", self.numbers),
            Layer("a name for a loop contract", self.loop_names),
        )

    def with_address_reads(self, text: str, program: WholeProgram) -> str:
        return _text_with((*self.layers(program), Layer("the question for an address in a number", tuple(read.wrap for read in self.address_reads))), text)

    def refuse_crossings(self, text: str, program: WholeProgram) -> None:
        for checks in (PointerChecks.NONE, PointerChecks.EVERY_ACCESS, PointerChecks.COPIED_POINTERS):
            inserted = self.with_pointer_checks(checks)
            if inserted is not None:
                _refuse_crossings(inserted.layers(program), text)

    def every_check(self, text: str, program: WholeProgram) -> str:
        return _text_with(self.layers(program), text)

    def mandatory_checks(self, text: str, program: WholeProgram) -> str:
        return _text_with(self.layers(program, with_optional_checks=False), text, self.in_a_copy)

    def _truth_values(self, program: WholeProgram) -> tuple[Wrap, ...]:
        checks = self.truth_values
        if program.bytes_in_truth_values:
            return tuple(chain(*checks))
        return checks.in_this_unit + checks.in_shared_functions if program.truth_values_behind_pointers else checks.in_this_unit

    def _exact_accesses(self, program: WholeProgram) -> Iterator[Wrap]:
        addressed = {(element.begin, element.end) for element in self.pointed_elements}
        for access in self.accesses:
            if may_be_one_kind(access.kinds, program.member_arrays) and (access.exact.begin, access.exact.end) not in addressed:
                yield access.exact

    def _written_literals(self, program: WholeProgram) -> Iterator[Wrap]:
        for write in self.literal_writes if program.literals else ():
            if write.is_certain or program.writers_used_as_values:
                yield from write.checks
