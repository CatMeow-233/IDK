from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path

import pytest
from review_support import (
    DRIVER,
    DRIVER_LABEL,
    DRIVER_TEXT,
    HARNESS,
    HARNESS_LABEL,
    ORACLE,
    ORACLE_HARNESS,
    OWN_ORACLE_HARNESS,
    SOURCE,
    TARGET,
    Project,
    TOOL_ERROR_EXIT,
    approve_interactively,
    entry,
    names,
    program,
    review,
    review_json,
    tree_digest,
    write_project,
)

from leanc.backends import approved_programs
from leanc.backends.approved_programs import approved_program_definitions
from leanc.cli import main
from leanc.foundation.workspace import Workspace
from leanc.rules.c_symbols import library_reasons
from leanc.rules.editable_definitions import (
    CPP_NOT_COMPUTED,
    ProgramReading,
    ProgramTool,
    classified_definitions,
    definitions_lines,
    unread,
)
from leanc.specs.approval import LEDGER_FILE, approvals_dir, check_approval, leanc_home, protected_file_hashes
from leanc.specs.loader import load_spec
from leanc.toolchain.context import BackendContext, VerifyOptions

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
CPP_EXAMPLE = "cpp_ring_buffer"
DRIVER_ONLY_NAME = "crc_debug"
OBJECT_NAME = "crc_seed"
RESERVED_HOOK = "__crc_hook"
SPEC_ID = "crc-two"
VOLATILE_RECORD_FIELDS = ("approved_at", "signature")
NEVER_LISTED = ("nondet_char", "__CPROVER_assume", "__assert_fail", "strcmp", "memcpy", "__asan_report_load1",
                "__ubsan_handle_add_overflow", "main", RESERVED_HOOK)
EDITABLE_INCLUDING_HARNESS = '#include "../src/crc.c"\n' + ORACLE_HARNESS
RESERVED_AND_LIBRARY_HARNESS = ORACLE_HARNESS.replace(
    "    assert(r == crc32(0, b, 2));",
    "    unsigned char c[2];\n    memcpy(c, b, 2);\n    __CPROVER_assume(c[0] == b[0]);\n"
    "    assert(r == (unsigned long)__crc_hook(c[0]));",
).replace("#include <assert.h>", "#include <assert.h>\n#include <string.h>")
RESERVED_DRIVER = DRIVER_TEXT.replace("    return 2;\n}", "    return __crc_hook(2);\n}")
DRIVER_ONLY_DRIVER = DRIVER_TEXT.replace("    return 2;\n}", "    crc_debug();\n    return 2;\n}")
OBJECT_HARNESS = ORACLE_HARNESS.replace("crc32(0, b, 2)", "crc32(crc_seed, b, 2)")


def _readings(needed: set[str]) -> list[ProgramReading]:
    return [ProgramReading(HARNESS_LABEL, ProgramTool.CBMC, frozenset(needed))]


def test_pure_classifier_keeps_only_names_for_the_editable_code():
    needed = {TARGET, ORACLE, *NEVER_LISTED}
    library = library_reasons({}, frozenset(), frozenset(), frozenset(), frozenset())
    definitions = classified_definitions(TARGET, _readings(needed), library, {})
    assert [e.name for e in definitions.names] == [TARGET, ORACLE]
    assert definitions.complete


def test_target_comes_first_even_when_no_program_needs_it():
    definitions = classified_definitions(TARGET, _readings(set()), {}, {})
    assert [(e.name, e.used_by) for e in definitions.names] == [(TARGET, ())]
    assert any("no approved program that was read uses it" in line for line in definitions_lines(definitions))


def test_target_used_by_comes_from_the_needs_even_for_a_library_name():
    definitions = classified_definitions(TARGET, _readings({TARGET}), {TARGET: "a library name"}, {})
    assert definitions.names[0].used_by == (HARNESS_LABEL,)


def test_unread_keeps_the_reason_a_program_already_has():
    failed = ProgramReading(DRIVER_LABEL, ProgramTool.NATIVE, None, "nm missing")
    readings = unread([*_readings({TARGET}), failed], "classifier failed")
    assert [r.reason for r in readings] == ["classifier failed", "nm missing"]


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_crc32_oracle_lists_the_target_and_the_oracle(capsys, tmp_path):
    project = write_project(tmp_path / "p")
    rc, definitions = review_json(capsys, project)
    assert rc == 0 and definitions["complete"] is True and definitions["not_computed"] is None
    assert names(definitions) == [TARGET, ORACLE]
    assert entry(definitions, TARGET) == {
        "name": TARGET, "target": True, "used_by": [HARNESS_LABEL, DRIVER_LABEL], "declared_at": "include/crc.h:4",
        "replaceable_in": [],
    }
    assert entry(definitions, ORACLE)["used_by"] == [HARNESS_LABEL]
    assert entry(definitions, ORACLE)["declared_at"] == "include/crc.h:3"
    assert program(definitions, HARNESS_LABEL) == {
        "program": HARNESS_LABEL, "tool": ProgramTool.CBMC.value, "read": True, "reason": None, "names": [ORACLE, TARGET],
        "replaceable": [],
    }
    assert program(definitions, DRIVER_LABEL)["names"] == [TARGET]
    rc, text, _ = review(capsys, project)
    assert rc == 0 and "NOT READ:" not in text
    assert f"  - {TARGET} (the target); used by {HARNESS_LABEL}, {DRIVER_LABEL}; declared at include/crc.h:4" in text
    assert "can compare editable code with editable code" in text


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_review_json_shape(capsys, tmp_path):
    rc, data, _ = review(capsys, write_project(tmp_path / "p"), "--json")
    assert rc == 0
    assert set(data) == {"spec_id", "version", "spec_hash", "changes_since_approval", "protected_files",
                         "editable_definitions"}
    assert set(data["protected_files"]) == {HARNESS, "include/crc.h", DRIVER}
    definitions = data["editable_definitions"]
    assert set(definitions) == {"complete", "target", "names", "programs", "not_computed"}
    assert definitions["target"] == TARGET
    assert all(set(e) == {"name", "target", "used_by", "declared_at", "replaceable_in"} for e in definitions["names"])
    assert all(set(p) == {"program", "tool", "read", "reason", "names", "replaceable"} for p in definitions["programs"])


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_fresh_project_without_the_editable_file(capsys, tmp_path):
    rc, definitions = review_json(capsys, write_project(tmp_path / "p", source=None))
    assert rc == 0 and names(definitions) == [TARGET, ORACLE]


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_editable_file_content_does_not_shape_the_list(capsys, tmp_path):
    rc, definitions = review_json(capsys, write_project(tmp_path / "p", source="this is not C\n"))
    assert rc == 0 and names(definitions) == [TARGET, ORACLE]


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_harness_with_its_own_oracle_needs_only_the_target(capsys, tmp_path):
    rc, definitions = review_json(capsys, write_project(tmp_path / "p", harness=OWN_ORACLE_HARNESS))
    assert rc == 0 and names(definitions) == [TARGET]


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_a_name_only_the_driver_needs(capsys, tmp_path):
    project = write_project(
        tmp_path / "p", harness=OWN_ORACLE_HARNESS, driver=DRIVER_ONLY_DRIVER, header_extra="void crc_debug(void);\n"
    )
    rc, definitions = review_json(capsys, project)
    assert rc == 0 and names(definitions) == [TARGET, DRIVER_ONLY_NAME]
    assert entry(definitions, DRIVER_ONLY_NAME)["used_by"] == [DRIVER_LABEL]
    assert entry(definitions, DRIVER_ONLY_NAME)["declared_at"] is None


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_an_extern_object(capsys, tmp_path):
    project = write_project(tmp_path / "p", harness=OBJECT_HARNESS, header_extra="extern unsigned long crc_seed;\n")
    rc, definitions = review_json(capsys, project)
    assert rc == 0 and names(definitions) == [TARGET, ORACLE, OBJECT_NAME]
    assert entry(definitions, OBJECT_NAME) == {
        "name": OBJECT_NAME, "target": False, "used_by": [HARNESS_LABEL], "declared_at": "include/crc.h:5",
        "replaceable_in": [],
    }


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_reserved_library_and_runtime_names_are_never_listed(capsys, tmp_path):
    project = write_project(
        tmp_path / "p", harness=RESERVED_AND_LIBRARY_HARNESS, driver=RESERVED_DRIVER, header_extra="int __crc_hook(int);\n"
    )
    rc, definitions = review_json(capsys, project)
    assert rc == 0 and definitions["complete"] is True
    assert names(definitions) == [TARGET]


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_harness_that_includes_an_editable_file_is_not_read(capsys, monkeypatch, tmp_path):
    temporary = tmp_path / "tmp"
    temporary.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temporary))
    project = write_project(tmp_path / "p", harness=EDITABLE_INCLUDING_HARNESS)
    rc, definitions = review_json(capsys, project)
    assert rc == TOOL_ERROR_EXIT and definitions["complete"] is False
    harness = program(definitions, HARNESS_LABEL)
    assert harness["read"] is False and harness["names"] == []
    assert harness["reason"] == f"includes the editable file {SOURCE}: {approved_programs.EDITABLE_CONSEQUENCE}"
    rc, text, _ = review(capsys, project)
    assert rc == TOOL_ERROR_EXIT
    assert f"NOT READ: {HARNESS_LABEL}" in text and "the list may be missing names" in text
    assert list(temporary.iterdir()) == []


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_missing_nm_is_not_read_and_approval_still_works(capsys, monkeypatch, tmp_path):
    project = write_project(tmp_path / "p")
    monkeypatch.setattr(approved_programs, "first_tool", lambda names, finder: None)
    rc, definitions = review_json(capsys, project)
    assert rc == TOOL_ERROR_EXIT
    assert program(definitions, DRIVER_LABEL) == {
        "program": DRIVER_LABEL, "tool": ProgramTool.NATIVE.value, "read": False, "reason": approved_programs.NO_NM,
        "names": [], "replaceable": [],
    }
    assert program(definitions, HARNESS_LABEL)["read"] is True
    rc, err = approve_interactively(monkeypatch, capsys, project)
    assert rc == 0 and f"NOT READ: {DRIVER_LABEL}" in err
    assert check_approval(load_spec(project.spec), Workspace(project.root)).approved


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_changed_protected_file_is_not_read(tmp_path):
    project = write_project(tmp_path / "p")
    spec = load_spec(project.spec)
    shown = {**protected_file_hashes(spec, Workspace(project.root)), HARNESS: "0" * 64}
    definitions = approved_program_definitions(spec, project.root, shown, VerifyOptions())
    assert not definitions.complete
    assert all(not view.read and view.reason == f"{HARNESS} changed while it was read, or is also an editable path; run again"
               for view in definitions.programs)


def _approval_state(root: Path) -> tuple[dict, dict]:
    record = json.loads((approvals_dir(root) / f"{SPEC_ID}.json").read_text(encoding="utf-8"))["current"]
    ledger = json.loads((leanc_home() / LEDGER_FILE).read_text(encoding="utf-8"))["entries"]
    stable = {key: value for key, value in record.items() if key not in VOLATILE_RECORD_FIELDS}
    return stable, ledger[f"{os.path.realpath(root)}::{SPEC_ID}"]


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_approval_record_and_ledger_do_not_depend_on_the_review(capsys, monkeypatch, tmp_path):
    shown = write_project(tmp_path / "shown")
    rc, err = approve_interactively(monkeypatch, capsys, shown)
    assert rc == 0 and "Names the approved programs take from the editable code" in err
    first = _approval_state(shown.root)
    failing = write_project(tmp_path / "failing")
    with monkeypatch.context() as patched:
        patched.setattr(approved_programs, "first_tool", lambda names, finder: None)
        rc, err = approve_interactively(patched, capsys, failing)
    assert rc == 0 and "NOT READ:" in err
    second = _approval_state(failing.root)
    skipped = write_project(tmp_path / "skipped")
    assert main(["spec", "approve", skipped.spec, "--by", "reviewer", "--yes"]) == 0
    third = _approval_state(skipped.root)
    assert first[0] == second[0] == third[0]
    assert first[1] == second[1] == third[1]


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_yes_runs_no_tool_and_points_at_the_review(capsys, monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(BackendContext, "run", lambda self, argv, **kwargs: calls.append(argv))
    project = write_project(tmp_path / "p")
    assert main(["spec", "approve", project.spec, "--by", "reviewer", "--yes"]) == 0
    captured = capsys.readouterr()
    out = captured.out
    assert calls == [] and "Reading the approved programs" not in captured.out + captured.err
    assert "--yes skipped the review screen; `leanc spec review SPEC` shows it" in out
    assert main(["spec", "approve", project.spec, "--by", "reviewer", "--yes", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["approved_by"] == "reviewer" and calls == []


def test_cpp_spec_is_not_computed(capsys, tmp_path):
    root = tmp_path / CPP_EXAMPLE
    shutil.copytree(EXAMPLES / CPP_EXAMPLE, root, ignore=shutil.ignore_patterns(".leanc"))
    rc, data, _ = review(capsys, Project(root), "--json")
    definitions = data["editable_definitions"]
    assert rc == 0 and definitions["not_computed"] == CPP_NOT_COMPUTED and definitions["programs"] == []
    assert definitions["complete"] is False and [e["target"] for e in definitions["names"]] == [True]


def test_spec_without_an_approved_program_shows_the_target(capsys, tmp_path):
    rc, definitions = review_json(capsys, write_project(tmp_path / "p", harness=None, driver=None))
    assert rc == 0 and definitions["complete"] is True and definitions["programs"] == []
    assert names(definitions) == [TARGET]


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_review_leaves_the_project_and_no_throwaway_directory(capsys, monkeypatch, tmp_path):
    temporary = tmp_path / "tmp"
    temporary.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temporary))
    project = write_project(tmp_path / "p")
    before = tree_digest(project.root)
    rc, definitions = review_json(capsys, project)
    assert rc == 0 and names(definitions) == [TARGET, ORACLE]
    assert tree_digest(project.root) == before
    assert list(temporary.iterdir()) == []
    assert (project.root / SOURCE).is_file() and (project.root / DRIVER).is_file()
