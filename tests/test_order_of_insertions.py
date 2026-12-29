from __future__ import annotations

from dataclasses import replace

import pytest
from check_agreement_support import checked_text
from enum_operand_support import SOURCE

from leanc.backends.cbmc import operand_conversions
from leanc.backends.cbmc.insertions import CROSSING, Insertions, PointerCheckedText, WholeProgram
from leanc.backends.cbmc.operand_conversions import ReadUnit
from leanc.rules.clang_tree import RefusedCode, Wrap
from leanc.rules.union_arrays import UnionText, UnionTexts

TEXT = "int a = f(b) + c;\n"
CALL, SUM, REST = (8, 12), (8, 16), (10, 16)
INSIDE_EACH_OTHER = Insertions(
    held=(Wrap(*CALL, "<held ", ">"),), mandatory=(Wrap(*SUM, "<check ", ">"),), statements=(Wrap(0, 17, "{ ", " }"), Wrap(4, 4, "own_", "")),
    unions=UnionTexts((UnionText((Wrap(*SUM, "{", "}"),)),)), steps=(Wrap(*SUM, "<step ", ">"),), looks=(Wrap(*SUM, "<look ", ">"),),
)


def test_the_order_of_the_layers_decides_only_between_insertions_of_one_place():
    INSIDE_EACH_OTHER.refuse_crossings(TEXT, WholeProgram())
    assert INSIDE_EACH_OTHER.every_check(TEXT, WholeProgram()) == "{ int own_a = {<look <check <step <held f(b)> + c>>>}; }\n"


@pytest.mark.parametrize("inserted, one, other", [
    (Insertions(held=(Wrap(*CALL, "(", ")"),), mandatory=(Wrap(*REST, "(", ")"),)), "a pointer that is called", "a checked or corrected operation"),
    (Insertions(held=(Wrap(*CALL, "(", ")"),), copied_pointers=PointerCheckedText((Wrap(*REST, "(", ")"),), ())), "a pointer that is called", "the check of a pointer"),
    (Insertions(unions=UnionTexts((UnionText((Wrap(*CALL, "{", "}"),)),)), steps=(Wrap(*REST, "(", ")"),)), "the union around a member", "a step written as an assignment"),
    (Insertions(looks=(Wrap(*CALL, "(", ")"),), order=(Wrap(*REST, "(", ")"),)), "a run of the compiled program", "the check of an open order"),
], ids=["two operations", "only with pointer checks", "a union", "a look"])
def test_two_insertions_that_end_inside_each_other_are_refused_with_both_names(inserted, one, other):
    with pytest.raises(RefusedCode) as refused:
        inserted.refuse_crossings(TEXT, WholeProgram())
    begin, middle, end = CROSSING.format(one="|", other="|", code="f(b) + c").split("|")
    found = str(refused.value)
    assert found.startswith(begin) and found.endswith(end) and middle in found and refused.value.offset == CALL[0]
    assert found.index(one) < found.index(other)


def test_the_text_with_looks_holds_every_other_insertion_or_is_refused():
    unit = ReadUnit(TEXT, inserted=replace(INSIDE_EACH_OTHER, looks=()))
    assert unit.with_looks((Wrap(*SUM, "<look ", ">"),), WholeProgram()) == INSIDE_EACH_OTHER.every_check(TEXT, WholeProgram())
    with pytest.raises(RefusedCode, match="each would end inside the other"):
        unit.with_looks((Wrap(*REST, "<look ", ">"),), WholeProgram())


@pytest.mark.usefixtures("needs_clang")
def test_a_unit_with_such_insertions_gets_no_text(tmp_path, monkeypatch):
    text = f'# 1 "{SOURCE}"\n' + "static int one(int x) { return x + 1; }\nstatic int (*const table[1])(int) = {one};\nint both(int n) { return table[n](n) + 1; }\n"
    call = text.index("table[n]")
    monkeypatch.setattr(operand_conversions, "block_ends", lambda *_: (Wrap(call + 3, call + 12, "{ ", " }"),))
    problem = checked_text(tmp_path, text, ()).text
    assert f"{SOURCE}:3" in problem.summary and "table[n](n)" in problem.summary and "each would end inside the other" in problem.summary
