from __future__ import annotations

from pathlib import Path

import pytest
from front_end_words_support import run_in
from record_layout_support import HARNESS, HEADER_FILE, PLAIN_HEADER, SOURCE_FILE, layout_project, tally_source

from leanc.backends.cbmc import gate, run_cbmc
from leanc.backends.cbmc.harness_definitions import DETACHED_CONSEQUENCE, DETACHED_NAME_RULE_ID
from leanc.backends.cbmc.shared_definitions import UnitTable, detached_names
from leanc.backends.cbmc.symbol_table import SHOW_SYMBOL_TABLE, parse_symbol_table
from leanc.foundation.status import Outcome
from leanc.toolchain.tools import find_cbmc

OTHER_FILE = "src/a.c"
OWNER = "static int level = 1;\nint first(void) { return level++; }\n"
DEFINER = "int level;\nint second(void) { return level; }\n"
READER = "extern int level;\nint second(void);\nint main(void) { level = 7; __CPROVER_assert(second() == 7, \"stored\"); return 0; }\n"
APART = {
    "one_sharer": ({"a.c": OWNER, "b.c": DEFINER, "h.c": "int first(void);\nint main(void) { return first(); }\n"}, []),
    "two_static": ({"a.c": OWNER, "b.c": OWNER.replace("first", "third"), "h.c": "int first(void);\nint main(void) { return first(); }\n"}, []),
    "local_name": ({"a.c": "int first(void) { static int level; return level++; }\n", "b.c": DEFINER, "h.c": READER}, []),
    "parameter": ({"a.c": "int first(int level) { return level; }\n", "b.c": DEFINER, "h.c": READER}, []),
    "tag": ({"a.c": "struct level { int v; };\nint first(struct level *l) { return l->v; }\n", "b.c": DEFINER, "h.c": READER}, []),
    "object": ({"a.c": OWNER, "b.c": DEFINER, "h.c": READER}, ["level"]),
    "function": (
        {"a.c": "static int second(void) { return 1; }\nint first(void) { return second(); }\n", "b.c": DEFINER, "h.c": READER}, ["second"],
    ),
}
LEVEL_HEADER = PLAIN_HEADER.replace("#endif", "extern unsigned w_level;\nunsigned w_step(unsigned step);\n#endif")
LEVEL_HARNESS = HARNESS.replace("    unsigned total", "    w_level = nondet_uchar();\n    unsigned total")
STEP = "static unsigned {name};\nunsigned w_step(unsigned step);\nunsigned w_step(unsigned step)\n{{\n    {name} = step;\n    return {name};\n}}\n"
SOURCE = tally_source("unsigned w_level;", "w_step(0) + (w_level == 0xA7 ? 9 : 0)")


def tables(directory: Path, units: dict[str, str]) -> list[UnitTable]:
    found = []
    for name, text in units.items():
        (directory / name).write_text(text, encoding="utf-8")
        table = parse_symbol_table(run_in(directory, [str(find_cbmc()), name, *SHOW_SYMBOL_TABLE]).stdout)
        assert not isinstance(table, str), table
        found.append(UnitTable(name, table))
    return found


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("case", APART)
def test_a_static_name_that_other_files_share_is_found(tmp_path, case):
    units, names = APART[case]
    found = detached_names(tables(tmp_path, units))
    assert [item.split(" ")[0] for item in found] == names
    assert all("static: a.c a.c:1" in item and "b.c b.c:" in item and "h.c h.c:" in item for item in found), found


@pytest.mark.usefixtures("needs_cbmc")
def test_cbmc_gives_each_file_its_own_object_beside_a_static_one(tmp_path):
    tables(tmp_path, {"a.c": OWNER, "b.c": DEFINER, "h.c": READER})
    joined = run_in(tmp_path, [str(find_cbmc()), "b.c", "h.c"])
    apart = run_in(tmp_path, [str(find_cbmc()), "a.c", "b.c", "h.c"])
    assert "VERIFICATION SUCCESSFUL" in joined.stdout and "VERIFICATION FAILED" in apart.stdout


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_the_bounded_gate_does_not_pass_a_program_that_cbmc_takes_apart(tmp_path, monkeypatch):
    def outcome(place: str, name: str):
        other = ((OTHER_FILE, STEP.format(name=name)),)
        return run_cbmc(layout_project(tmp_path / place, source=SOURCE, header=LEVEL_HEADER, harness=LEVEL_HARNESS, more_sources=other))

    refused = outcome("refused", "w_level")
    assert refused.outcome is Outcome.ERROR and DETACHED_CONSEQUENCE in refused.summary, refused.summary
    assert f"w_level (static: {OTHER_FILE} {OTHER_FILE}:1; shared by harness {HEADER_FILE}:" in refused.details[gate.DETACHED_NAMES.detail_key]
    assert DETACHED_NAME_RULE_ID in {found.rule_id for found in refused.diagnostics}
    real = outcome("renamed", "w_last")
    assert real.outcome is Outcome.FAIL and real.failures[0].location.file == SOURCE_FILE, real.summary
    monkeypatch.setattr(gate, "detached_name_problem", lambda *_: None)
    assert outcome("not-asked", "w_level").outcome is Outcome.PASS
