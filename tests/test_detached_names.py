from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest
from front_end_words_support import run_in
from record_layout_support import HARNESS, HEADER_FILE, PLAIN_HEADER, SOURCE_FILE, layout_project, tally_source

from leanc.backends.cbmc import gate, run_cbmc
from leanc.backends.cbmc.bodiless import HAS_A_PRIVATE_BODY
from leanc.backends.cbmc.harness_definitions import (
    CONSTANT_RULE_ID, DETACHED_CONSEQUENCE, DETACHED_NAME, DETACHED_NAME_RULE_ID, INCOMPATIBLE_RULE_ID, INCOMPATIBLE_TYPES, RESERVED_NAME,
    RESERVED_NAME_RULE_ID, SEVERAL_SYMBOLS,
)
from leanc.backends.cbmc.link_order import (
    contested_names, link_order, names_of_several_symbols, shared_names_of_library_helpers, split_names,
)
from leanc.backends.cbmc.program_inputs import ProgramInputs, linked_in_order
from leanc.backends.cbmc.shared_definitions import UnitTable, external_definitions
from leanc.backends.cbmc.symbol_table import SHOW_SYMBOL_TABLE, SymbolTable, parse_symbol_table
from leanc.foundation.status import Outcome
from leanc.toolchain.tools import find_cbmc

OTHER_FILE = "src/a.c"
OWNER = "static int level = 1;\nint first(void) { return level++; }\n"
DEFINER = "int level;\nint second(void) { return level; }\n"
READER = "extern int level;\nint second(void);\nint main(void) { level = 7; __CPROVER_assert(second() == 7, \"stored\"); return 0; }\n"
SPLITS = {
    "static_object": OWNER,
    "static_constant": "static const int level = 1;\nint first(void) { return level; }\n",
    "static_function": "static int level(void) { return 1; }\nint first(void) { return level(); }\n",
    "extern_inline": "extern inline int level(void) { return 1; }\nint first(void) { return level(); }\n",
    "typedef_of_a_number": "typedef int level;\nint first(level v) { return v; }\n",
    "typedef_of_an_enum": "typedef enum { DARK, LIT } level;\nint first(level v) { return v == LIT; }\n",
    "typedef_of_a_tag": "typedef struct level { int v; } level;\nint first(level *l) { return l->v; }\n",
    "typedef_of_a_function_pointer": "typedef int (*level)(void);\nint first(level l) { return l(); }\n",
    "typedef_in_a_sizeof": "typedef struct { char v[7]; } level;\nint first(void) { return (int)sizeof(level); }\n",
    "typedef_of_a_member": "typedef int level;\nstruct lamp { level v; };\nint first(struct lamp *l) { return l->v; }\n",
}
KEEPS_IT_WHOLE = {
    "unused_typedef": "typedef int level;\nint first(int v) { return v; }\n",
    "typedef_in_a_block": "int first(int v) { typedef int level; level w = v; return w; }\n",
    "tag": "struct level { int v; };\nint first(struct level *l) { return l->v; }\n",
    "enumerator": "enum lamp { level = 4 };\nint first(int v) { return v + level; }\n",
    "local_name": "int first(void) { static int level; return level++; }\n",
    "parameter": "int first(int level) { return level; }\n",
    "member": "struct lamp { int level; };\nint first(struct lamp *l) { return l->level; }\n",
    "label": "int first(int v) { if (v) goto level; v++; level: return v; }\n",
    "extern_in_a_block": "int first(void) { extern int level; return level; }\n",
}
IN_A_CIRCLE = {
    "a.c": "static unsigned w_red = 1;\nextern unsigned w_green;\nunsigned w_blue;\nunsigned w_first(void) { return w_red + w_green + w_blue; }\n",
    "b.c": "static unsigned w_green = 1;\nextern unsigned w_blue;\nunsigned w_red;\nunsigned w_second(void) { return w_red + w_green + w_blue; }\n",
    "c.c": "static unsigned w_blue = 1;\nextern unsigned w_red;\nunsigned w_green;\nunsigned w_third(void) { return w_red + w_green + w_blue; }\n",
}
OPEN_CIRCLE = {**IN_A_CIRCLE, "d.c": "extern unsigned w_red, w_green;\nunsigned w_fourth(void) { return w_red + w_green; }\n"}
FUNCTIONS_BY_A_TYPE = "typedef int operation(int, int);\noperation add;\nint first(void) { return add(1, 2); }\n"
LEVEL_HEADER = PLAIN_HEADER.replace("#endif", "extern unsigned w_level;\nunsigned w_step(unsigned step);\n#endif")
LEVEL_HARNESS = HARNESS.replace("    unsigned total", "    w_level = nondet_uchar();\n    unsigned total")
STEP = "static unsigned {name};\nunsigned w_step(unsigned step);\nunsigned w_step(unsigned step)\n{{\n    {name} = step;\n    return {name};\n}}\n"
TYPED_STEP = "typedef unsigned {name};\nunsigned w_step(unsigned step);\nunsigned w_step(unsigned step)\n{{\n    {name} kept = step;\n    return kept;\n}}\n"
STEPS = {"static": STEP, "typedef": TYPED_STEP}
WRONG, RIGHT = "w_step(0) + (w_level == 0xA7 ? 9 : 0)", "w_step(0) + (w_level > 255 ? 9 : 0)"
LEVEL_FILE, LEVEL = "src/z.c", "unsigned w_level;\n"
STORE_OVER_TWO_MEMBERS = """extern unsigned w_level;
struct w_ends { unsigned count, last; };
struct w_box { unsigned count, last, other; };
static unsigned w_stored(void)
{
    struct w_ends ends = {4, 5};
    struct w_box box = {1, 2, 3};
    *(struct w_ends *)&box = ends;
    return box.count + box.last + box.other;
}
"""


def table_of(directory: Path, *names: str) -> SymbolTable:
    table = parse_symbol_table(run_in(directory, [str(find_cbmc()), *names, *SHOW_SYMBOL_TABLE]).stdout)
    assert not isinstance(table, str), table
    return table


def tables(directory: Path, units: dict[str, str]) -> list[UnitTable]:
    for name, text in units.items():
        (directory / name).write_text(text, encoding="utf-8")
    return [UnitTable(name, table_of(directory, name)) for name in units]


def linked_as(directory: Path, units: dict[str, str], order: list[int]) -> list[str]:
    named = {f"{number}_{list(units)[position]}": units[list(units)[position]] for number, position in enumerate(order)}
    for name, text in named.items():
        (directory / name).write_text(text, encoding="utf-8")
    return list(named)


def _split(units: list[UnitTable]) -> list[str]:
    return [item.split(" ")[0] for item in split_names(units)]


def holds(directory: Path, names: list[str]) -> bool:
    shown = run_in(directory, [str(find_cbmc()), *names]).stdout
    assert "VERIFICATION" in shown, shown
    return "VERIFICATION SUCCESSFUL" in shown


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("case", SPLITS)
def test_a_private_name_splits_a_shared_one_unless_its_file_is_linked_later(tmp_path, case):
    units = {"a.c": SPLITS[case], "b.c": DEFINER, "h.c": READER}
    found = tables(tmp_path, units)
    assert split_names(found) == ["level (private in a.c a.c:1; shared by b.c b.c:1, h.c h.c:1)"]
    assert names_of_several_symbols(table_of(tmp_path, *units)) == ["level"] and not holds(tmp_path, list(units))
    order = link_order(found)
    renamed = linked_as(tmp_path, units, order)
    assert split_names([found[position] for position in order]) == []
    assert names_of_several_symbols(table_of(tmp_path, *renamed)) == [] and holds(tmp_path, renamed)


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("case", KEEPS_IT_WHOLE)
def test_any_other_use_of_the_name_keeps_the_shared_one_whole(tmp_path, case):
    units = {"a.c": KEEPS_IT_WHOLE[case], "b.c": DEFINER, "h.c": READER}
    found = tables(tmp_path, units)
    assert contested_names(found) == set() and split_names(found) == []
    assert names_of_several_symbols(table_of(tmp_path, *units)) == [] and holds(tmp_path, list(units))


@pytest.mark.usefixtures("needs_cbmc")
def test_a_name_that_one_other_file_uses_is_not_contested(tmp_path):
    second_owner = OWNER.replace("first", "third")
    assert contested_names(tables(tmp_path, {"a.c": OWNER, "b.c": DEFINER, "c.c": second_owner})) == set()


@pytest.mark.usefixtures("needs_cbmc")
def test_names_that_collide_in_a_circle_are_reported(tmp_path):
    found = tables(tmp_path, OPEN_CIRCLE)
    assert link_order(found[:3]) == [0, 1, 2] and _split(found[:3]) == ["w_red"]
    assert link_order(found) == [3, 0, 1, 2] and _split([found[3], *found[:3]]) == []
    assert link_order(found[1:], linked_before=found[:1]) == [0, 1, 2] and _split(found) == ["w_red"]


@pytest.mark.usefixtures("needs_cbmc")
def test_a_helper_of_the_library_models_is_no_shared_name(tmp_path):
    units = {"a.c": "int leanc_text_ends;\n", "b.c": "extern int leanc_text_ends;\nint first(void) { return leanc_text_ends; }\n"}
    assert shared_names_of_library_helpers(tables(tmp_path, units)) == ["leanc_text_ends (a.c a.c:1, b.c b.c:1)"]


@pytest.mark.usefixtures("needs_cbmc")
def test_a_function_declared_by_a_function_type_is_no_definition(tmp_path):
    declared = tables(tmp_path, {"a.c": FUNCTIONS_BY_A_TYPE})[0].symbols
    assert external_definitions(declared).keys() == {"first"} and "add" in declared


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("step", STEPS)
def test_the_bounded_gate_links_the_file_of_the_private_name_after_the_others(tmp_path, step):
    def verdict(place: str, index: str, declarations: str = STORE_OVER_TWO_MEMBERS):
        other = ((OTHER_FILE, STEPS[step].format(name="w_level")), (LEVEL_FILE, LEVEL))
        source = tally_source(declarations, index)
        return run_cbmc(layout_project(tmp_path / place, source=source, header=LEVEL_HEADER, harness=LEVEL_HARNESS, more_sources=other))

    right = verdict("right", f"{RIGHT} + (w_stored() == 12 ? 0 : 9)")
    wrong = verdict("wrong", WRONG, "extern unsigned w_level;")
    assert right.outcome is Outcome.PASS, right.summary
    assert wrong.outcome is Outcome.FAIL and wrong.failures[0].location.file == SOURCE_FILE, wrong.summary
    for mode in ("verify", "vacuity", "stores"):
        linked = {Path(argument).name for argument in right.details["argv"][mode] if argument.endswith(".i")}
        assert {name for name in linked if name[0] != "+"} == {"0_w.i", "1_a.i", "2_z.i", "3_w_harness.i"}, (mode, linked)


@dataclass(frozen=True)
class _Named:
    target: str


def test_more_than_ten_files_are_linked_in_the_order_of_their_numbers(tmp_path):
    ctx = layout_project(tmp_path, source=tally_source(""))
    order = [*range(10, -1, -1), 11]
    texts = [tmp_path / f"{position}.i" for position in range(len(order))]
    for text in texts:
        text.write_text(text.name, encoding="utf-8")
    read = tuple((_Named(f"src/f{position}.i"), None) for position in range(len(order)))
    inputs = linked_in_order(ctx, ProgramInputs((), tuple(map(str, texts)), (), (), read=read), order)
    as_cbmc_links_them = sorted(inputs.verify, key=lambda path: Path(path).name)
    assert [Path(path).read_text(encoding="utf-8") for path in as_cbmc_links_them] == [f"{position}.i" for position in order]
    assert [unit.target for unit, _ in inputs.read] == [f"src/{Path(path).name}" for path in inputs.verify]


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_a_vacuous_harness_is_found_beside_a_private_name(tmp_path):
    harness = LEVEL_HARNESS.replace("w_level = nondet_uchar();", "w_level = nondet_uchar();\n    unsigned level = w_level;")
    harness = harness.replace('    LEANC_REACH("called");\n', '    if (w_now() != level) {\n        LEANC_REACH("called");\n    }\n')
    assert "unsigned level" in harness and "w_now" in harness
    header = LEVEL_HEADER.replace("unsigned w_step", "unsigned w_now(void);\nunsigned w_step")
    other = ((OTHER_FILE, TYPED_STEP.format(name="w_level")), (LEVEL_FILE, f"{LEVEL}unsigned w_now(void) {{ return w_level; }}\n"))
    source = tally_source("extern unsigned w_level;", "w_step(0)")
    result = run_cbmc(layout_project(tmp_path, source=source, header=header, harness=harness, more_sources=other))
    assert result.outcome is Outcome.INCONCLUSIVE and "vacuous harness" in result.summary, result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_a_shared_name_of_lean_c_is_refused_with_its_own_reason(tmp_path):
    source, other = tally_source("extern unsigned leanc_total;", "leanc_total > 9 ? 0 : 0"), ((OTHER_FILE, "unsigned leanc_total;\n"),)
    result = run_cbmc(layout_project(tmp_path, source=source, more_sources=other))
    assert result.outcome is Outcome.ERROR and {found.rule_id for found in result.diagnostics} == {RESERVED_NAME_RULE_ID}
    assert result.summary.startswith(f"{RESERVED_NAME}: leanc_total ({SOURCE_FILE} {SOURCE_FILE}:2, {OTHER_FILE} {OTHER_FILE}:1); "), result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_a_name_that_no_order_keeps_whole_is_refused_before_any_counterexample(tmp_path, monkeypatch):
    def verdict(place: str):
        files = tuple((f"src/{name}", text) for name, text in IN_A_CIRCLE.items())
        return run_cbmc(layout_project(tmp_path / place, source=tally_source("", "9"), more_sources=files))

    refused = verdict("refused")
    assert refused.outcome is Outcome.ERROR and refused.failures == [], refused.summary
    assert refused.summary.startswith(f"{DETACHED_NAME}: w_red (private in src/a.c src/a.c:1; shared by") and DETACHED_CONSEQUENCE in refused.summary
    assert {found.rule_id for found in refused.diagnostics} == {DETACHED_NAME_RULE_ID}
    monkeypatch.setattr(gate, "split_name_problem", lambda *_: None)
    assert verdict("not-asked").outcome is Outcome.FAIL


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_the_linked_table_is_asked_before_a_pass(tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "contested_names", lambda _: set())
    monkeypatch.setattr(gate, "split_name_problem", lambda *_: None)
    other = ((OTHER_FILE, STEP.format(name="w_level")),)
    result = run_cbmc(
        layout_project(tmp_path, source=tally_source(LEVEL, WRONG), header=LEVEL_HEADER, harness=LEVEL_HARNESS, more_sources=other)
    )
    assert result.outcome is Outcome.ERROR and result.summary.startswith(f"{SEVERAL_SYMBOLS}: w_level;"), result.summary


JOINED = {
    "result": ("bool w_odd(unsigned step);", "unsigned char w_odd(unsigned step) { return (unsigned char)(step & 2u); }\n", INCOMPATIBLE_RULE_ID),
    "old_style": ("int w_odd(float area);", "int w_odd(area) float area; { return area == 1.0f; }\n", INCOMPATIBLE_RULE_ID),
    "old_style_that_cbmc_cannot_join": ("int w_odd(double area);", "int w_odd(area) float area; { return area == 1.0f; }\n", INCOMPATIBLE_RULE_ID),
    "constant": ("extern unsigned w_odd;", "const unsigned w_odd = 0;\n", CONSTANT_RULE_ID),
    "alike": ("unsigned char w_odd(unsigned);", "unsigned char w_odd(const unsigned step) { return (unsigned char)(step & 2u); }\n", None),
    "read_only_view": ("extern const unsigned w_odd;", "unsigned w_odd = 0;\n", None),
}


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("case", JOINED)
def test_the_bounded_gate_does_not_pass_declarations_that_do_not_fit(tmp_path, case):
    declaration, definition, rule = JOINED[case]
    index = "w_odd(1) ? 0 : 0" if "(" in declaration else "w_odd > 9 ? 0 : 0"
    source = tally_source(f"#include <stdbool.h>\n{declaration}", index)
    result = run_cbmc(layout_project(tmp_path, source=source, more_sources=((OTHER_FILE, definition),)))
    if rule is None:
        assert result.outcome is Outcome.PASS, result.summary
    else:
        assert result.outcome is Outcome.ERROR and rule in {found.rule_id for found in result.diagnostics}, result.summary
        assert f"w_odd ({OTHER_FILE} {OTHER_FILE}:1, {SOURCE_FILE} {SOURCE_FILE}:3)" in result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_a_counterexample_is_shown_beside_declarations_that_do_not_fit(tmp_path):
    declaration, definition, _ = JOINED["result"]
    source = tally_source(f"#include <stdbool.h>\n{declaration}", "w_odd(1) ? 9 : 9")
    result = run_cbmc(layout_project(tmp_path, source=source, more_sources=((OTHER_FILE, definition),)))
    assert result.outcome is Outcome.FAIL and result.failures and f"{INCOMPATIBLE_TYPES}: w_odd (" in result.summary, result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("own_use", ["", "unsigned w_twice(unsigned step) { return w_step(step) + w_step(step); }\n"])
def test_an_extern_inline_body_is_named_in_the_refusal(tmp_path, own_use):
    header = PLAIN_HEADER.replace("#endif", "unsigned w_step(unsigned step);\n#endif")
    body = f"extern inline unsigned w_step(unsigned step) {{ return step; }}\n{own_use}"
    result = run_cbmc(layout_project(tmp_path, source=tally_source("", "w_step(0)"), header=header, more_sources=((OTHER_FILE, body),)))
    assert result.outcome is Outcome.INCONCLUSIVE and result.failures == [], result.summary
    assert "body-less function(s) w_step() " in result.summary
    assert HAS_A_PRIVATE_BODY.format(function="w_step", place=f"{OTHER_FILE}:1") in result.summary
    assert result.details["bodiless_functions"]["unmodelled"] == [f"w_step{'$link1' if own_use else ''}"]
