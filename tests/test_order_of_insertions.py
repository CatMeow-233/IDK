from __future__ import annotations

from dataclasses import replace

import pytest
from check_agreement_support import checked_text
from enum_operand_support import SOURCE

from leanc.backends.cbmc import operand_conversions
from leanc.backends.cbmc.insertions import CROSSING, Insertions, PointerCheckedText, WholeProgram
from leanc.backends.cbmc.operand_conversions import ReadUnit
from leanc.rules.clang_tree import RefusedCode, Wrap
from leanc.rules.inserted_checks import instead_of
from leanc.rules.store_places import StoredPlace, StoredPlaces
from leanc.rules.union_arrays import UnionText, UnionTexts
from leanc.rules.variable_arguments import ArgumentsOfAnyType

TEXT = "int a = f(b) + c;\n"
CALL, SUM, REST = (8, 12), (8, 16), (10, 16)
INSIDE_EACH_OTHER = Insertions(
    held=(Wrap(*CALL, "<held ", ">"),), mandatory=(Wrap(*SUM, "<check ", ">"),), statements=(Wrap(0, 17, "{ ", " }"), Wrap(4, 4, "own_", "")),
    unions=UnionTexts((UnionText((Wrap(*SUM, "{", "}"),)),)), steps=(Wrap(*SUM, "<step ", ">"),), looks=(Wrap(*SUM, "<look ", ">"),),
    arguments=ArgumentsOfAnyType((Wrap(*SUM, "<mark ", ">"),), (Wrap(*SUM, "<read ", ">"),)), hidden_places=(Wrap(*SUM, "<store ", ">"),),
    stored_places=StoredPlaces((StoredPlace(frozenset(), "struct row", Wrap(*SUM, "<end ", ">")),)), named_arrays=(Wrap(*SUM, "<array ", ">"),),
    numbers=(Wrap(*SUM, "<number ", ">"),), ends=(Wrap(*SUM, "<fail ", ">"),), loop_names=(Wrap(*SUM, "<name ", ">"),),
)
PROGRAM = WholeProgram(moved_elements=frozenset({"struct row"}))


def test_the_order_of_the_layers_decides_only_between_insertions_of_one_place():
    INSIDE_EACH_OTHER.refuse_crossings(TEXT, PROGRAM)
    inside = "<mark <look <check <read <store <end <array <step <number <name <held f(b)> + c>>>>>>>>>>"
    assert INSIDE_EACH_OTHER.every_check(TEXT, PROGRAM) == f"{{ int own_a = <fail {{{inside}}}>; }}\n"
    without_an_end = inside.replace("<end ", "").replace(">>", ">", 1)
    assert INSIDE_EACH_OTHER.every_check(TEXT, WholeProgram()) == f"{{ int own_a = <fail {{{without_an_end}}}>; }}\n"


@pytest.mark.parametrize("inserted, one, other", [
    (Insertions(held=(Wrap(*CALL, "(", ")"),), mandatory=(Wrap(*REST, "(", ")"),)), "a pointer that is called", "a checked or corrected operation"),
    (Insertions(held=(Wrap(*CALL, "(", ")"),), copied_pointers=PointerCheckedText((Wrap(*REST, "(", ")"),), ())), "a pointer that is called", "the check of a pointer"),
    (Insertions(unions=UnionTexts((UnionText((Wrap(*CALL, "{", "}"),)),)), steps=(Wrap(*REST, "(", ")"),)), "the union around a member", "a step written as an assignment"),
    (Insertions(looks=(Wrap(*CALL, "(", ")"),), order=(Wrap(*REST, "(", ")"),)), "a run of the compiled program", "the check of an open order"),
    (Insertions(numbers=(instead_of(*SUM, "one"),), order=(Wrap(*REST, "(", ")"),)), "the value of a macro", "the check of an open order"),
    (Insertions(numbers=(instead_of(*SUM, "one"),), statements=(Wrap(16, 16, "put; ", ""), Wrap(12, 12, "", " put;"))), "the value of a macro", "a statement"),
], ids=["two operations", "only with pointer checks", "a union", "a look", "in code that is taken out", "a statement in code that is taken out"])
def test_two_insertions_that_end_inside_each_other_are_refused_with_both_names(inserted, one, other):
    with pytest.raises(RefusedCode) as refused:
        inserted.refuse_crossings(TEXT, WholeProgram())
    begin, middle, end = CROSSING.format(one="|", other="|", code="f(b) + c").split("|")
    found = str(refused.value)
    assert found.startswith(begin) and found.endswith(end) and middle in found and refused.value.offset == CALL[0]
    assert found.index(one) < found.index(other)


@pytest.mark.parametrize("beside, text", [
    (Wrap(8, 8, "", "_own"), "int a = _own/* f(b) + c */one;\n"), (Wrap(16, 16, "+ 1", ""), "int a = /* f(b) + c */one+ 1;\n"), (Wrap(8, 8, "own_", ""), None), (Wrap(16, 16, "", "_own"), None),
], ids=["a name in front", "code behind", "code that would stand inside", "a name that would stand inside"])
def test_an_insertion_directly_beside_code_that_is_taken_out_stays_in_the_text(beside, text):
    inserted = Insertions(numbers=(instead_of(*SUM, "one"),), loop_names=(beside,))
    if text is None:
        with pytest.raises(RefusedCode, match="the value of a macro .* a name for a loop contract"):
            inserted.refuse_crossings(TEXT, WholeProgram())
    else:
        inserted.refuse_crossings(TEXT, WholeProgram())
        assert inserted.every_check(TEXT, WholeProgram()) == text


def test_the_text_with_looks_holds_every_other_insertion_or_is_refused():
    unit = ReadUnit(TEXT, inserted=replace(INSIDE_EACH_OTHER, looks=()))
    assert unit.with_looks((Wrap(*SUM, "<look ", ">"),), PROGRAM) == INSIDE_EACH_OTHER.every_check(TEXT, PROGRAM)
    with pytest.raises(RefusedCode, match="each would end inside the other"):
        unit.with_looks((Wrap(*REST, "<look ", ">"),), WholeProgram())


@pytest.mark.usefixtures("needs_clang")
def test_a_unit_with_such_insertions_gets_no_text(tmp_path, monkeypatch):
    text = f'# 1 "{SOURCE}"\n' + "static int one(int x) { return x + 1; }\nstatic int (*const table[1])(int) = {one};\nint both(int n) { return table[n](n) + 1; }\n"
    call = text.index("table[n]")
    monkeypatch.setattr(operand_conversions, "block_ends", lambda *_: (Wrap(call + 3, call + 12, "{ ", " }"),))
    problem = checked_text(tmp_path, text, ()).text
    assert f"{SOURCE}:3" in problem.summary and "table[n](n)" in problem.summary and "each would end inside the other" in problem.summary
