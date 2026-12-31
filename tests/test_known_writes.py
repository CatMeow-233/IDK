from __future__ import annotations

import sys
from collections.abc import Collection, Iterator, Sequence
from pathlib import Path

import known_object_support
import pytest
from known_object_support import cbmc, failed, read_unit
from known_writes_support import (
    BY_NAME, CUT, EVERY_FORM, FEW_HELPERS, FILES, HELD, HELPERS, KNOWN, OTHER_FILES, REACHED, READING, TYPES, UNKNOWN_DECLARATIONS, UNSEEN, alone,
    file_of, forms, functions, with_an_address_as_a_number,
)

from leanc.backends.cbmc.insertions import PointerChecks
from leanc.backends.cbmc.known_objects import second_run
from leanc.backends.cbmc.library_models import known_object_model
from leanc.backends.cbmc.operand_conversions import ReadUnit, with_arrays_handed_over
from leanc.backends.cbmc.output import PROPERTY_HOLDS
from leanc.backends.cbmc.unknown_pointers import Proof, unknown_pointer_diagnostic
from leanc.foundation.models import Location
from leanc.lang.clang_ast import VAR_DECL
from leanc.rules.clang_nodes import CALL, Unit, called_function, nodes
from leanc.rules.clang_tree import KEPT_CHILDREN, children
from leanc.rules.cut_pointers import may_cut_a_pointer
from leanc.rules.known_forms import ATOMIC_ACCESS, ATOMIC_ACCESSES, ATTRIBUTES, CONVERSIONS, LIBRARY, NODES, OPERATORS, Doubt, unknown_forms
from leanc.rules.loose_pointers import Loose, loose_pointers
from leanc.rules.place_types import PlaceTypes, Shapes
from leanc.rules.pointer_bytes import CopiedPointers
from leanc.rules.pointer_sources import CONDITIONAL_WITHOUT_A_MIDDLE

pytestmark = pytest.mark.usefixtures("needs_clang", "needs_cbmc")


def handed_over(tmp_path: Path, text: str) -> ReadUnit:
    return with_arrays_handed_over([read_unit(tmp_path, text)])[0]


def the_tables_refuse(units: Sequence[Unit]) -> bool:
    return any(unknown_forms(units)) or any(loose_pointers(units))


def functions_alone(unit: Unit) -> Iterator[Unit]:
    shared = [declaration for declaration in unit.declarations if not declaration.get("name", "").startswith("form_")]
    for declaration in unit.declarations:
        if declaration not in shared:
            yield Unit(unit.name, [*shared, {**declaration, "name": "main"}])


def test_every_known_write_that_leaves_its_place_fails_a_check(tmp_path):
    text = forms(HELD)
    read, model = handed_over(tmp_path, text), tmp_path / "known_object.i"
    model.write_text(known_object_model(PointerChecks.EVERY_ACCESS, read.tells.literals), encoding="utf-8")
    checked = cbmc(tmp_path, read.with_pointer_checks(PointerChecks.EVERY_ACCESS).text, known_object_support._own_models(tmp_path, read), model)
    assert checked.results, checked.errors
    lines = {int(result["sourceLocation"]["line"]) for result in checked.results if result["status"] != PROPERTY_HOLDS and "line" in result.get("sourceLocation", {})}
    first = text.split("\n").index(next(line for line in text.split("\n") if line.startswith("    if (form == 0)")))
    assert [name for at, name in enumerate(HELD) if first + at not in lines] == []


@pytest.fixture(scope="module")
def moved(tmp_path_factory) -> dict[str, Unit]:
    names = {**CUT, **BY_NAME}
    return dict(zip(names, functions_alone(read_unit(tmp_path_factory.mktemp("moved"), functions(names)).tree), strict=True))


@pytest.mark.parametrize("name", [*CUT, *BY_NAME])
def test_a_write_that_no_check_holds_may_cut_a_pointer(moved, name):
    assert the_tables_refuse([moved[name]]) and may_cut_a_pointer([moved[name]], ())


@pytest.mark.parametrize("name", UNSEEN)
def test_an_array_whose_check_is_not_there_may_cut_a_pointer(tmp_path, name):
    unit = handed_over(tmp_path, alone(UNSEEN[name]))
    assert not the_tables_refuse([unit.tree]) and may_cut_a_pointer([unit.tree], unit.tells.array_flows)


@pytest.fixture(scope="module")
def kept(tmp_path_factory) -> dict[str, Unit]:
    return dict(zip(KNOWN, functions_alone(read_unit(tmp_path_factory.mktemp("kept"), functions(KNOWN, FEW_HELPERS)).tree), strict=True))


@pytest.mark.parametrize("name", KNOWN)
def test_an_ordinary_write_keeps_its_place(kept, name):
    assert not the_tables_refuse([kept[name]])


@pytest.mark.parametrize("name", UNKNOWN_DECLARATIONS)
def test_a_declaration_that_no_table_names_may_cut_a_pointer(tmp_path, name):
    assert the_tables_refuse([read_unit(tmp_path, alone("one.level = 1;", UNKNOWN_DECLARATIONS[name])).tree])


@pytest.mark.parametrize("name", REACHED)
def test_only_code_that_can_run_has_to_be_known(tmp_path, name):
    helpers, statement, may_cut = REACHED[name]
    assert the_tables_refuse([read_unit(tmp_path, alone(statement, helpers=helpers)).tree]) == may_cut


ONE_NAME_BEHIND_VOID = "one name for two records behind void"
INVENTED = {
    "a node": (NODES, "kind", "InventedExpr"),
    "a conversion": (CONVERSIONS, "castKind", "InventedCast"),
    "an operator": ({name for names in OPERATORS.values() for name in names}, "opcode", "<=>"),
    "an attribute": (ATTRIBUTES, "kind", "InventedAttr"),
    "a function of the library": (LIBRARY, "name", "invented"),
    "an atomic access": (ATOMIC_ACCESSES, "name", "__atomic_invented"),
}
PLAIN = "{ size word __attribute__((unused)) = 1; __atomic_store_n(&word, 2, 5); memset(&one, 0, sizeof one); }"


def _replaced(node: dict, names: Collection[str], key: str, invented: str) -> bool:
    if node.get(key) in names:
        node[key] = invented
        return True
    return any(_replaced(part, names, key, invented) for part in [*children(node), *(node[key] for key in ("referencedDecl",) if key in node)])


@pytest.mark.parametrize("what", INVENTED)
def test_what_no_table_names_may_cut_a_pointer(tmp_path, what):
    unit = read_unit(tmp_path, alone(PLAIN)).tree
    assert not may_cut_a_pointer([unit], ())
    names, key, invented = INVENTED[what]
    assert any(_replaced(declaration, names, key, invented) for declaration in unit.declarations if declaration.get("name") == "main")
    assert may_cut_a_pointer([unit], ())


def test_every_entry_of_the_tables_stands_in_a_program_of_these_tests(tmp_path, moved, kept):
    programs = {"held": forms(HELD), "every form": EVERY_FORM, "reading": READING}
    trees = [read_unit(tmp_path, text).tree for text in programs.values()]
    found = [node for unit in (*trees, *moved.values(), *kept.values()) for declaration in unit.declarations for node in nodes(declaration)]
    assert {*NODES, *ATTRIBUTES} - {node["kind"] for node in found} == set()
    assert CONVERSIONS.keys() - {node.get("castKind") for node in found} == set()
    assert {(kind, name) for kind, names in OPERATORS.items() for name in names} - {(node["kind"], node.get("opcode")) for node in found} == set()
    assert LIBRARY.keys() - {called_function(node) for node in found if node["kind"] == CALL} == set()
    assert ATOMIC_ACCESSES - {node.get("name") for node in found if node["kind"] == ATOMIC_ACCESS} == set()


def test_the_functions_that_only_read_write_nothing(tmp_path):
    read = read_unit(tmp_path, READING)
    assert failed(cbmc(tmp_path, read.text, known_object_support._own_models(tmp_path, read))) == set()


def test_a_walk_through_an_object_made_arbitrary_is_refuted(tmp_path):
    statement = "one.next = &end; void __CPROVER_havoc_object(void *); __CPROVER_havoc_object(&one); __CPROVER_assert(cells(&one) > 0, \"walked\");"
    read = read_unit(tmp_path, alone(statement, helpers=HELPERS))
    assert not any(unknown_forms([read.tree])) and failed(cbmc(tmp_path, read.text, known_object_support._own_models(tmp_path, read)))


@pytest.mark.parametrize("name", FILES)
def test_the_files_of_a_program_are_read_together(tmp_path, name):
    first, is_known = FILES[name]
    units = [read_unit(tmp_path, text).tree for text in (file_of(first), *(file_of(text, with_records=False) for text in OTHER_FILES[name]))]
    assert the_tables_refuse(units) != is_known


@pytest.mark.parametrize("change", ["", "at += 4;"])
def test_a_number_that_holds_an_address_is_followed(tmp_path, change):
    assert the_tables_refuse([read_unit(tmp_path, with_an_address_as_a_number(change)).tree]) == (change != "")


def test_two_records_of_one_name_are_told_apart_in_the_reason(tmp_path):
    units = [read_unit(tmp_path, text).tree for text in (file_of(FILES[ONE_NAME_BEHIND_VOID][0]), file_of(OTHER_FILES[ONE_NAME_BEHIND_VOID][0], with_records=False))]
    assert "made for `struct other` is used here as a pointer to another `struct other`" in loose_pointers(units)[0].why


def test_a_struct_without_members_is_shown_by_its_name(tmp_path):
    name = "one tag for a struct without members and another behind void"
    units = [read_unit(tmp_path, text).tree for text in (file_of(FILES[name][0]), file_of(OTHER_FILES[name][0], with_records=False))]
    assert "made for `struct kind` is used here as a pointer to another `struct kind`" in loose_pointers(units)[0].why


def test_a_call_without_its_last_argument_is_no_known_call(tmp_path):
    unit = read_unit(tmp_path, alone("memset(&one, 0, sizeof one);")).tree
    assert not the_tables_refuse([unit])
    [call] = [node for node in unit.nodes() if node["kind"] == CALL and called_function(node) == "memset"]
    children(call).pop()
    assert any(unknown_forms([unit]))


def test_a_type_that_is_not_read_is_unknown():
    types = PlaceTypes([], Shapes(), "0")
    assert {written: types.of(written) for written in TYPES} == TYPES


def test_the_refusal_names_the_line_that_may_cut_a_link(moved):
    unit = moved["a part of a block that another function made"]
    line = next(at for at, code in enumerate(functions(CUT).split("\n")) if code.startswith("static struct cell *cleared("))
    second = second_run(CopiedPointers(), (), [unit], ())
    why, *_ = second.cut_by
    assert second.proof is Proof.OF_WHOLE_NUMBERS and why.shown() == f"src/impl.c:{line}: one block of the heap is used as `struct cell` and as `struct part`"
    refusal = unknown_pointer_diagnostic(["cell in cells()"], cut_by=second.cut_by)
    assert why.shown() in refusal.message and refusal.location == Location(file="src/impl.c", line=line)
    assert unknown_pointer_diagnostic(["cell in cells()"], cut_by=[Doubt("no line")]).location is None
    assert second_run(CopiedPointers(in_bytes=True), (), [unit], ()).cut_by == second.cut_by


def test_a_reason_that_says_more_stands_in_front(moved):
    *others, last = loose_pointers([moved["a pointer that the harness leaves open"]])
    assert last.why == Loose.MADE_BY_NOTHING_KNOWN.value and others


def test_a_program_that_cannot_be_read_may_cut_a_pointer(tmp_path):
    unit = read_unit(tmp_path, alone("struct cell *cell = &one; cell->level = 1;")).tree
    assert may_cut_a_pointer((), ()) and not may_cut_a_pointer([unit], ())
    [value] = [children(node) for node in unit.nodes() if node.get("name") == "cell" and node["kind"] == VAR_DECL]
    plain = value[0]
    for _ in range(sys.getrecursionlimit()):
        value[0] = {"kind": CONDITIONAL_WITHOUT_A_MIDDLE, "type": plain["type"], KEPT_CHILDREN: [value[0], plain]}
    assert [doubt.why for doubt in loose_pointers([unit])] == [Loose.NESTED_TOO_DEEPLY.value]
