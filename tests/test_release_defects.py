from __future__ import annotations

import json
from pathlib import Path

import pytest
from front_end_words_support import run_in
from record_layout_support import PLAIN_HEADER, SIGNATURE, layout_project, tally_source

from leanc.backends.cbmc import run_cbmc
from leanc.foundation.status import Outcome
from leanc.toolchain.cprover import TESTED_BOUNDED_CBMC, cbmc_release
from leanc.toolchain.tools import find_cbmc, find_clang, tool_version

ROOT = Path(__file__).resolve().parent.parent
PROGRAMS = ROOT / "tests" / "fixtures" / "release_defects"
DEFECTS = json.loads((PROGRAMS / "defects.json").read_text(encoding="utf-8"))
IDS = [defect["id"] for defect in DEFECTS]
KEYS = ["id", "units", "options", "wrong", "shown_by", "upstream", "fixed_upstream", "answer"]
MEASURED_RELEASE = "5.95.1"
VALUE, SANITIZER, STANDARD = "value", "sanitizer", "standard"
ENTERS_THE_TARGET = "(void)w_tally((const unsigned char[1]){0}, 1);"
CBMC_OPTIONS = (
    "--bounds-check", "--pointer-check", "--pointer-overflow-check", "--signed-overflow-check", "--undefined-shift-check", "--div-by-zero-check",
    "--unwind", "9", "--unwinding-assertions",
)
SANITIZERS = ("-fsanitize=address,undefined,unsigned-integer-overflow", "-fno-sanitize-recover=all")
SOUND = "VERIFICATION FAILED"
MISSED = "VERIFICATION SUCCESSFUL"
GONE = "CBMC {release} reports what {id} shows ({wrong}); Lean C's own answer to it, {answer}, is no longer needed for this release"


def test_the_list_is_complete():
    assert all(list(defect) == KEYS and defect["wrong"] and defect["shown_by"] in (VALUE, SANITIZER, STANDARD) for defect in DEFECTS)
    assert len(set(IDS)) == len(IDS)
    listed = [unit for defect in DEFECTS for unit in defect["units"]]
    assert sorted(listed) == sorted(path.name for path in PROGRAMS.glob("*.c"))
    assert all((ROOT / defect["answer"]).is_file() for defect in DEFECTS if defect["answer"] is not None)


def test_the_list_was_measured_with_every_release_that_the_cbmc_gate_is_tested_on():
    assert (MEASURED_RELEASE,) == TESTED_BOUNDED_CBMC


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("defect", DEFECTS, ids=IDS)
def test_the_release_has_the_defect(defect):
    cbmc = str(find_cbmc())
    done = run_in(PROGRAMS, [cbmc, *defect["units"], *CBMC_OPTIONS, *defect["options"]])
    release = cbmc_release(tool_version(cbmc))
    assert SOUND in done.stdout or MISSED in done.stdout, done.stdout[-800:] + done.stderr[-800:]
    assert MISSED in done.stdout, GONE.format(release=release, **defect)


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("defect", [defect for defect in DEFECTS if defect["shown_by"] != STANDARD], ids=lambda defect: defect["id"])
def test_the_build_shows_the_defect(tmp_path, defect):
    program = tmp_path / "program"
    options = SANITIZERS if defect["shown_by"] == SANITIZER else ()
    built = run_in(PROGRAMS, [str(find_clang()), "-w", "-g", *options, "-o", str(program), *defect["units"]])
    assert built.returncode == 0, built.stderr
    assert run_in(tmp_path, [str(program)]).returncode != 0


def _read_by_both(name: str) -> str:
    return (PROGRAMS / name).read_text(encoding="utf-8").replace("#ifdef __CPROVER__", "#if 1").replace('"defect.h"', '"w.h"')


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("defect", DEFECTS, ids=IDS)
def test_the_cbmc_gate_passes_only_where_the_list_names_no_answer(tmp_path, defect):
    *others, main = defect["units"]
    body, end, closing = _read_by_both(main).rpartition("return 0;")
    harness = f'#include "leanc.h"\n{SIGNATURE};\n{body}{ENTERS_THE_TARGET} LEANC_REACH("end"); {end}{closing}'
    sources = tuple((f"src/{name}", _read_by_both(name)) for name in others)
    header = PLAIN_HEADER + _read_by_both("defect.h")
    result = run_cbmc(layout_project(tmp_path, source=tally_source(""), header=header, harness=harness, more_sources=sources))
    assert (result.outcome is Outcome.PASS) == (defect["answer"] is None), result.summary
    assert result.details.get("target_entered") is not False, result.summary
