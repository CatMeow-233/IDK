from __future__ import annotations

import pytest
from record_layout_support import (
    ELEMENT_DISTANCE,
    HEADER_WITHOUT_A_SIZE_TYPEDEF,
    Shape,
    clang_index_is_outside_the_window,
    clang_runs_the_index_outside_the_window,
    declarations_forging_a_list_entry,
    held_layout_problem,
    layout_refusal,
    second_element_of,
    verdict_names_every_held_problem,
    without_the_constant_check,
    without_the_layout_step,
    without_the_target_check,
    without_the_text_comparison,
    without_the_unapplied_flag_step,
)

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.findings import UNAPPLIED_FLAGS
from leanc.backends.cbmc.gate import CONSTANT_AGREEMENT, RECORD_LAYOUT_PROBLEM
from leanc.backends.cbmc.record_layouts import RECORD_LAYOUT_RULE_ID
from leanc.foundation.status import Outcome

VA_LIST_TAG = "__va_list_tag"
LONG_SIZE_INDEX = "(~0UL >> 31 >> 1) ? 0 : 4"
ANOTHER_TARGET = (
    "wrote an object of the format elf32-i386 with 4-byte addresses, not elf64-x86-64 with 8-byte addresses: "
    "the unit is compiled for another target"
)
NO_RECORD_OF_THE_64_BIT_TARGET = f"does not hold struct {VA_LIST_TAG}"
PLAIN_THIRTY_TWO_BIT_UNIT = Shape("", LONG_SIZE_INDEX, flags=("-m32",))
FORGING_THIRTY_TWO_BIT_UNIT = Shape(
    declarations_forging_a_list_entry(VA_LIST_TAG), LONG_SIZE_INDEX, flags=("-m32",), header=HEADER_WITHOUT_A_SIZE_TYPEDEF
)
OTHER_TARGETS = {
    "-m32": PLAIN_THIRTY_TWO_BIT_UNIT,
    "-m16": Shape("", LONG_SIZE_INDEX, flags=("-m16",)),
    "-m32 with a forged list entry of a record of the modelled target": FORGING_THIRTY_TWO_BIT_UNIT,
}
RECORD_CBMC_LAYS_OUT_WIDER = "struct w_measured { char c; int : 0; char d; }"
UNLISTED_BESIDE_A_FORGED_ENTRY = {
    VA_LIST_TAG: "clang laid out 1 record(s) named struct w_measured and its debug information lists 0",
    "w_measured": "clang laid out 2 record(s) named struct w_measured and its debug information lists 0",
}
TYPE_SIZES_NO_RECORD_CARRIES = {
    "-fshort-wchar": (Shape("", "(unsigned)(8 / sizeof(wchar_t))", flags=("-fshort-wchar",)), "is 4 for CBMC and 2 for clang"),
    "-mlong-double-64": (
        Shape("", "(unsigned)(64 / sizeof(long double)) - 2u", flags=("-mlong-double-64",), header=HEADER_WITHOUT_A_SIZE_TYPEDEF),
        "is 16 for CBMC and 8 for clang",
    ),
}


def _unlisted_beside_a_forged_entry(tag: str) -> Shape:
    return Shape(declarations_forging_a_list_entry(tag) + second_element_of(RECORD_CBMC_LAYS_OUT_WIDER), f"9 - {ELEMENT_DISTANCE}")


@pytest.fixture
def layout_step_alone(monkeypatch):
    without_the_text_comparison(monkeypatch)


@pytest.mark.parametrize("name", OTHER_TARGETS)
def test_a_unit_for_another_target_is_not_verified_whether_or_not_clang_finds_its_library_headers(tmp_path, needs_layout_tools, name):
    res = run_cbmc(OTHER_TARGETS[name].project(tmp_path))
    assert res.outcome in (Outcome.ERROR, Outcome.INCONCLUSIVE), res.summary
    held_layout_problem(res, ANOTHER_TARGET)


@pytest.mark.usefixtures("layout_step_alone")
@pytest.mark.parametrize("name", OTHER_TARGETS)
def test_a_unit_compiled_for_another_target_than_cbmc_models_is_refused(tmp_path, needs_layout_tools, name):
    shape = OTHER_TARGETS[name]
    assert clang_index_is_outside_the_window(tmp_path, shape)
    layout_refusal(run_cbmc(shape.project(tmp_path)), ANOTHER_TARGET, RECORD_LAYOUT_RULE_ID)


@pytest.mark.usefixtures("layout_step_alone")
@pytest.mark.parametrize("name", OTHER_TARGETS)
def test_without_the_layout_step_cbmc_passes_the_index_of_the_other_target(tmp_path, needs_layout_tools, monkeypatch, name):
    without_the_layout_step(monkeypatch)
    res = run_cbmc(OTHER_TARGETS[name].project(tmp_path))
    assert res.outcome is Outcome.PASS, res.summary


@pytest.mark.usefixtures("layout_step_alone")
def test_without_the_target_check_the_plain_unit_of_the_other_target_lacks_a_record_of_the_modelled_one(
    tmp_path, needs_layout_tools, monkeypatch
):
    without_the_target_check(monkeypatch)
    layout_refusal(run_cbmc(PLAIN_THIRTY_TWO_BIT_UNIT.project(tmp_path)), NO_RECORD_OF_THE_64_BIT_TARGET)


@pytest.mark.usefixtures("layout_step_alone")
def test_without_the_target_check_a_forged_list_entry_passes_the_unit_of_the_other_target(tmp_path, needs_layout_tools, monkeypatch):
    without_the_target_check(monkeypatch)
    res = run_cbmc(FORGING_THIRTY_TWO_BIT_UNIT.project(tmp_path))
    assert res.outcome is Outcome.PASS, res.summary
    assert RECORD_LAYOUT_PROBLEM not in res.details


@pytest.mark.parametrize("tag", UNLISTED_BESIDE_A_FORGED_ENTRY)
def test_a_forged_list_entry_does_not_hide_a_record_the_debug_information_lacks(tmp_path, needs_layout_tools, tag):
    shape = _unlisted_beside_a_forged_entry(tag)
    assert clang_runs_the_index_outside_the_window(tmp_path, shape)
    layout_refusal(run_cbmc(shape.project(tmp_path)), UNLISTED_BESIDE_A_FORGED_ENTRY[tag])


@pytest.mark.parametrize("tag", UNLISTED_BESIDE_A_FORGED_ENTRY)
def test_without_the_layout_step_cbmc_passes_the_record_beside_a_forged_entry(tmp_path, needs_layout_tools, monkeypatch, tag):
    without_the_layout_step(monkeypatch)
    res = run_cbmc(_unlisted_beside_a_forged_entry(tag).project(tmp_path))
    assert res.outcome is Outcome.PASS, res.summary


@pytest.mark.parametrize("flag", TYPE_SIZES_NO_RECORD_CARRIES)
def test_a_flag_that_resizes_a_type_no_record_carries_is_named_by_the_flag_step_and_the_constant_check(tmp_path, needs_layout_tools, flag):
    shape, fragment = TYPE_SIZES_NO_RECORD_CARRIES[flag]
    assert clang_index_is_outside_the_window(tmp_path, shape)
    res = run_cbmc(shape.project(tmp_path))
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    verdict_names_every_held_problem(res)
    assert f"compile.flags {flag}" in res.details[UNAPPLIED_FLAGS.detail_key]
    assert fragment in res.details[CONSTANT_AGREEMENT.detail_key]
    assert RECORD_LAYOUT_PROBLEM not in res.details


@pytest.mark.parametrize("flag", TYPE_SIZES_NO_RECORD_CARRIES)
def test_without_the_flag_step_the_constant_check_alone_refuses_the_resized_type(tmp_path, needs_layout_tools, monkeypatch, flag):
    shape, fragment = TYPE_SIZES_NO_RECORD_CARRIES[flag]
    without_the_unapplied_flag_step(monkeypatch)
    res = run_cbmc(shape.project(tmp_path))
    assert res.outcome is Outcome.ERROR and fragment in res.summary, res.summary
    assert RECORD_LAYOUT_PROBLEM not in res.details


@pytest.mark.parametrize("flag", TYPE_SIZES_NO_RECORD_CARRIES)
def test_without_the_flag_step_and_the_constant_check_the_resized_type_passes(tmp_path, needs_layout_tools, monkeypatch, flag):
    without_the_unapplied_flag_step(monkeypatch)
    without_the_constant_check(monkeypatch)
    res = run_cbmc(TYPE_SIZES_NO_RECORD_CARRIES[flag][0].project(tmp_path))
    assert res.outcome is Outcome.PASS, res.summary
