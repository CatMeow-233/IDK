from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from review_support import (
    DRIVER,
    DRIVER_LABEL,
    DRIVER_TEXT,
    HARNESS,
    HARNESS_LABEL,
    ORACLE,
    OWN_ORACLE_HARNESS,
    SOURCE,
    TARGET,
    TOOL_ERROR_EXIT,
    Project,
    approve_interactively,
    entry,
    names,
    program,
    review,
    review_json,
    write_project,
)

from leanc.backends import approved_programs
from leanc.backends.approved_programs import ReviewLimits, approved_program_definitions, stripped_spec
from leanc.backends.c_interface import InterfaceCollection
from leanc.backends.native_definitions import driver_symbols
from leanc.foundation.runner import Limits, ProcResult
from leanc.foundation.workspace import Workspace
from leanc.rules.editable_definitions import (
    REVIEW_STEP_CAP_S,
    ProgramReading,
    ProgramTool,
    classified_definitions,
    definitions_lines,
)
from leanc.rules.symbol_types import is_replaceable_definition
from leanc.specs.approval import protected_file_hashes
from leanc.specs.loader import load_spec
from leanc.toolchain.context import BackendContext, VerifyOptions, make_context

REPO = Path(__file__).resolve().parent.parent
LEAN_EXAMPLE = REPO / "examples" / "lean_clamp"
LEAN_PROOF = "lean/Proofs.lean"
LEAN_SOURCE = "src/clamp.c"
SUBPROCESS_GUARD_S = 120
OVERSIZED_BYTES = 17 * 1024 * 1024
HELPER = "src/helper.c"
ORACLE_FILE = "src/oracle.c"
PROTECTED_ORACLE = "include/oracle.c"
COUNTER = "crc_count"
SEEN = "crc_seen"
SKIP = "crc_skip"
WEAK_ORACLE_DRIVER = DRIVER_TEXT.replace(
    '#include "crc.h"\n',
    '#include "crc.h"\n__attribute__((weak)) unsigned long crc32(unsigned long c, const unsigned char *b, unsigned int n)\n'
    "{\n    return c + b[0] + n;\n}\n",
).replace("crc_two(zero) != crc_two(zero)", "crc_two(zero) != crc32(0, zero, 2)")
COMMON_DRIVER = DRIVER_TEXT.replace('#include "crc.h"\n', '#include "crc.h"\nint crc_skip;\n').replace(
    "    if (argc != 2) {", "    if (crc_skip) return 0;\n    if (argc != 2) {"
)
HAS_INCLUDE_HARNESS = OWN_ORACLE_HARNESS.replace(
    '#include "crc.h"\n', '#include "crc.h"\n#if __has_include("../src/helper.c")\n#include "../src/helper.c"\n#endif\n'
)
HAS_INCLUDE_DRIVER = DRIVER_TEXT.replace(
    '#include "crc.h"\n', '#include "crc.h"\n#if __has_include("../src/helper.c")\n#include "../src/helper.c"\n#endif\n'
)
SEARCH_PATH_HARNESS = OWN_ORACLE_HARNESS.replace('#include "crc.h"\n', '#include "crc.h"\n#include "oracle.c"\n')
TENTATIVE_HARNESS = OWN_ORACLE_HARNESS.replace(
    "int main(void)\n{\n",
    f"int {COUNTER};\nextern int {SEEN};\nint main(void)\n{{\n    {COUNTER}++;\n    {SEEN}++;\n",
)
HELPER_EDITABLE = (("editable: [src/crc.c]", "editable: [src/crc.c, src/helper.c]"),)
COMPILE_ONLY_GATES = (("gates: [compile, sanitizer, cbmc]", "gates: [compile]"),)
FAKE_LATER_S = 1_000_000.0
STRONG_ORACLE_DRIVER = WEAK_ORACLE_DRIVER.replace("__attribute__((weak)) ", "")
ASM_INCLUDE_DRIVER = DRIVER_TEXT.replace('#include "crc.h"\n', '#include "crc.h"\n__asm__(".include \\"src/crc.c\\"");\n')
LONG_VERIFY_TIMEOUT = (("timeout_s: 120", "timeout_s: 600"),)
WEAK_ORACLE_ROW = (
    f"  - {ORACLE}; {DRIVER_LABEL} defines it only in a non-strong form (weak, common, unique, indirect, absolute or "
    "another kind): a definition in the editable code may replace the driver's own or clash with it"
)
HEADER_ORACLE = "ref_sum"
HEADER_ORACLE_DEFINITION = (
    f"unsigned long {HEADER_ORACLE}(const unsigned char *b) {{ return (unsigned long)b[0] + b[1]; }}\n"
)
HEADER_ORACLE_HARNESS = OWN_ORACLE_HARNESS.replace("assert(r == oracle(b));", f"assert(r == {HEADER_ORACLE}(b));")
HARNESS_FILE_ORACLE_HARNESS = HEADER_ORACLE_HARNESS.replace("int main(void)\n", HEADER_ORACLE_DEFINITION + "int main(void)\n")
HEADER_ORACLE_ROW = (
    f"  - {HEADER_ORACLE}; {HARNESS_LABEL} defines it in a file other than the harness file itself: the editable code "
    "can compile the same definition, and CBMC keeps one body for both; declared at include/crc.h:5"
)
OLD_OVERSTRONG_CLAIMS = ("that no approved file defines", "so only the editable code can define them", "that definition replaces")


def _review_subprocess(spec: Path) -> tuple[int, dict]:
    env = {**os.environ, "PYTHONPATH": str(REPO), "PYTHONDONTWRITEBYTECODE": "1"}
    argv = [sys.executable, "-B", "-m", "leanc", "spec", "review", str(spec), "--json"]
    proc = subprocess.run(argv, capture_output=True, text=True, timeout=SUBPROCESS_GUARD_S, env=env, cwd=REPO, check=False)
    return proc.returncode, json.loads(proc.stdout)["editable_definitions"]


def _lean_project(tmp_path: Path) -> Path:
    root = tmp_path / "lean"
    shutil.copytree(LEAN_EXAMPLE, root, ignore=shutil.ignore_patterns(".leanc"))
    return root


def _make_unusable(path: Path, kind: str) -> None:
    path.unlink()
    if kind == "fifo":
        os.mkfifo(path)
    elif kind == "directory":
        path.mkdir()
    else:
        path.write_bytes(b"a" * OVERSIZED_BYTES)


def test_unknown_nm_letters_are_not_strong_definitions():
    assert not any(is_replaceable_definition(kind) for kind in ("T", "D", "B", "R", "t", "d", "b", "r", "U", "w", "v"))
    assert all(is_replaceable_definition(kind) for kind in ("W", "V", "C", "c", "u", "i", "I", "?", "Z", "G", "S", "A"))
    kinds = {"strong": "T", "weak": "W", "odd": "?", "needed": "U", "local": "t", "common": "C"}
    rows = [f"{name}|{'0' * 16}|   {kind}  |FUNC|{'0' * 16}|     |.text" for name, kind in kinds.items()]
    listing = "\n".join(["Name Value Class Type Size Line Section", *rows])
    symbols = driver_symbols(listing, "elf")
    assert symbols is not None
    assert symbols.needed == {"needed"} and symbols.replaceable == {"weak", "odd", "common"}


def test_stripped_spec_has_no_editable_path():
    spec = load_spec(str(LEAN_EXAMPLE / "spec.yaml"))
    assert spec.editable_paths() and spec.lean is not None and spec.lean.proofs
    stripped = stripped_spec(spec)
    assert stripped.editable_paths() == []
    assert stripped.protected_paths() == spec.protected_paths()


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_weak_driver_definition_is_replaceable(capsys, tmp_path):
    project = write_project(tmp_path / "p", harness=OWN_ORACLE_HARNESS, driver=WEAK_ORACLE_DRIVER)
    rc, definitions = review_json(capsys, project)
    assert rc == 0 and definitions["complete"] is True
    assert names(definitions) == [TARGET, ORACLE]
    assert entry(definitions, ORACLE)["used_by"] == [] and entry(definitions, ORACLE)["replaceable_in"] == [DRIVER_LABEL]
    assert program(definitions, DRIVER_LABEL)["replaceable"] == [ORACLE]
    rc, text, _ = review(capsys, project)
    assert WEAK_ORACLE_ROW in text.splitlines()


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_common_driver_object_is_replaceable(capsys, tmp_path):
    edits = (("flags: [-Wall, -Wextra, -Wpedantic]", "flags: [-Wall, -Wextra, -Wpedantic, -fcommon]"),)
    project = write_project(tmp_path / "p", harness=OWN_ORACLE_HARNESS, driver=COMMON_DRIVER, spec_edits=edits)
    rc, definitions = review_json(capsys, project)
    assert rc == 0 and names(definitions) == [TARGET, SKIP]
    assert entry(definitions, SKIP)["replaceable_in"] == [DRIVER_LABEL]


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_harness_conditional_include_of_an_editable_file_is_not_read(capsys, tmp_path):
    project = write_project(
        tmp_path / "p", harness=HAS_INCLUDE_HARNESS, spec_edits=HELPER_EDITABLE, extra_files={HELPER: "int x;\n"}
    )
    rc, definitions = review_json(capsys, project)
    assert rc == TOOL_ERROR_EXIT and definitions["complete"] is False
    harness = program(definitions, HARNESS_LABEL)
    assert harness["reason"] == f"includes the editable file {HELPER}: {approved_programs.EDITABLE_CONSEQUENCE}"
    assert program(definitions, DRIVER_LABEL)["read"] is True
    (project.root / HELPER).unlink()
    assert review_json(capsys, project) == (rc, definitions)


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_include_search_order_reaching_an_editable_file_is_not_read(capsys, tmp_path):
    edits = (
        ("editable: [src/crc.c]", "editable: [src/crc.c, src/oracle.c]"),
        ("headers: [include/crc.h]", "headers: [include/crc.h, include/oracle.c]"),
        ("include_dirs: [include]", "include_dirs: [src, include]"),
    )
    oracle = "static unsigned long oracle(const unsigned char *b) { return b[0]; }\n"
    project = write_project(
        tmp_path / "p", harness=SEARCH_PATH_HARNESS, spec_edits=edits,
        extra_files={ORACLE_FILE: oracle, PROTECTED_ORACLE: oracle},
    )
    rc, definitions = review_json(capsys, project)
    assert rc == TOOL_ERROR_EXIT
    assert program(definitions, HARNESS_LABEL)["reason"].startswith(f"includes the editable file {ORACLE_FILE}:")


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_driver_conditional_include_of_an_editable_file_is_not_read(capsys, tmp_path):
    project = write_project(
        tmp_path / "p", harness=OWN_ORACLE_HARNESS, driver=HAS_INCLUDE_DRIVER, spec_edits=HELPER_EDITABLE,
        extra_files={HELPER: "int x;\n"},
    )
    rc, definitions = review_json(capsys, project)
    assert rc == TOOL_ERROR_EXIT
    assert program(definitions, DRIVER_LABEL)["reason"].startswith(f"includes the editable file {HELPER}:")
    assert program(definitions, HARNESS_LABEL)["read"] is True


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_unused_program_reason_names_the_gate(capsys, tmp_path):
    project = write_project(
        tmp_path / "p", harness=HAS_INCLUDE_HARNESS, spec_edits=HELPER_EDITABLE + COMPILE_ONLY_GATES,
    )
    rc, definitions = review_json(capsys, project)
    assert rc == TOOL_ERROR_EXIT
    assert program(definitions, HARNESS_LABEL)["reason"].endswith(
        "; no gate in spec.gates uses it (it is read for the cbmc gate)"
    )


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_harness_tentative_definition_is_the_harness_own(capsys, tmp_path):
    project = write_project(tmp_path / "p", harness=TENTATIVE_HARNESS)
    rc, definitions = review_json(capsys, project)
    assert rc == 0 and names(definitions) == [TARGET, SEEN]


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_harness_definition_from_a_protected_header_is_replaceable(capsys, tmp_path):
    project = write_project(tmp_path / "p", harness=HEADER_ORACLE_HARNESS, header_extra=HEADER_ORACLE_DEFINITION)
    rc, definitions = review_json(capsys, project)
    assert rc == 0 and definitions["complete"] is True and names(definitions) == [TARGET, HEADER_ORACLE]
    listed = entry(definitions, HEADER_ORACLE)
    assert listed["used_by"] == [] and listed["replaceable_in"] == [HARNESS_LABEL]
    assert program(definitions, HARNESS_LABEL)["replaceable"] == [HEADER_ORACLE]
    assert program(definitions, DRIVER_LABEL)["replaceable"] == []
    rc, text, _ = review(capsys, project)
    assert HEADER_ORACLE_ROW in text.splitlines()
    own = write_project(tmp_path / "q", harness=HARNESS_FILE_ORACLE_HARNESS, driver=None)
    rc, definitions = review_json(capsys, own)
    assert rc == 0 and names(definitions) == [TARGET]
    assert program(definitions, HARNESS_LABEL)["replaceable"] == []


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("kind", ["fifo", "oversized", "directory"])
@pytest.mark.parametrize("rel", [LEAN_PROOF, LEAN_SOURCE])
def test_unusable_editable_path_does_not_change_the_list(tmp_path, kind, rel):
    root = _lean_project(tmp_path)
    expected = _review_subprocess(root / "spec.yaml")
    assert expected[0] == 0 and expected[1]["complete"] is True
    _make_unusable(root / rel, kind)
    assert _review_subprocess(root / "spec.yaml") == expected


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_placeholder_failure_makes_every_program_not_read(tmp_path):
    edits = (("headers: [include/crc.h]", "headers: [include/crc.h, src/crc.c/inner.h]"),)
    project = write_project(tmp_path / "p", source=None, spec_edits=edits, extra_files={"src/crc.c/inner.h": "\n"})
    spec = load_spec(project.spec)
    shown = protected_file_hashes(spec, Workspace(project.root))
    definitions = approved_program_definitions(spec, project.root, shown, VerifyOptions())
    assert definitions.programs and all(not view.read for view in definitions.programs)
    assert all(view.reason.startswith(approved_programs.PLACEHOLDER_FAILED) for view in definitions.programs)


class _FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_used_budget_leaves_the_remaining_programs_not_read(monkeypatch, tmp_path):
    project = write_project(tmp_path / "p")
    spec = load_spec(project.spec)
    shown = protected_file_hashes(spec, Workspace(project.root))
    clock = _FakeClock()
    harness = approved_programs._Reader.harness

    def harness_then_late(reader, program):
        found = harness(reader, program)
        clock.now = FAKE_LATER_S
        return found

    monkeypatch.setattr(approved_programs._Reader, "harness", harness_then_late)
    definitions = approved_program_definitions(spec, project.root, shown, VerifyOptions(), ReviewLimits(clock=clock))
    used = approved_programs.BUDGET_USED.format(budget=approved_programs.REVIEW_BUDGET_S)
    assert [(view.read, view.reason) for view in definitions.programs] == [(False, _library_budget_reason()), (False, used)]


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_budget_used_before_reading_runs_no_tool(monkeypatch, tmp_path):
    project = write_project(tmp_path / "p")
    spec = load_spec(project.spec)
    shown = protected_file_hashes(spec, Workspace(project.root))
    calls = []
    monkeypatch.setattr(BackendContext, "run", lambda self, argv, **kwargs: calls.append(argv))
    clock = _FakeClock()
    announced = []

    def announce(line: str) -> None:
        announced.append(line)
        clock.now = FAKE_LATER_S

    definitions = approved_program_definitions(
        spec, project.root, shown, VerifyOptions(), ReviewLimits(clock=clock), announce
    )
    assert calls == [] and len(announced) == 1 and "at most 120 s" in announced[0]
    assert all(not view.read and "time budget" in view.reason for view in definitions.programs)


def test_each_step_gets_the_smaller_of_its_cap_and_the_remaining_budget(monkeypatch, tmp_path):
    project = write_project(tmp_path / "p")
    ctx = make_context(stripped_spec(load_spec(project.spec)), project.root, tmp_path / "run")
    clock = _FakeClock()
    reviewing = approved_programs._review_context(ctx, [SOURCE], ReviewLimits(total_s=40, clock=clock), 0.0)
    seen = []
    def fake_run(self, argv, *, limits, **kwargs):
        seen.append(limits.timeout_s)
        return ProcResult(argv, str(tmp_path), 0, None, False, False, 0.0, "", "")

    monkeypatch.setattr(BackendContext, "run", fake_run)
    step = Limits(timeout_s=30)
    clock.now = 0.0
    reviewing.run(["true"], limits=step)
    clock.now = 25.0
    reviewing.run(["true"], limits=step)
    clock.now = 41.0
    proc = reviewing.run(["true"], limits=step)
    assert seen == [30, 15]
    assert proc.error and reviewing.budget_hit


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_interactive_approve_announces_the_reading(capsys, monkeypatch, tmp_path):
    rc, err = approve_interactively(monkeypatch, capsys, write_project(tmp_path / "p"))
    assert rc == 0
    announced = err.index("Reading the approved programs (compile and inspect only, nothing is run)")
    assert announced < err.index("Names the approved programs take from the editable code")
    rc, text, err = review(capsys, write_project(tmp_path / "q"))
    assert rc == 0 and "Reading the approved programs" in err and "Reading the approved programs" not in text
    rc, data, err = review(capsys, Project(tmp_path / "q"), "--json")
    assert rc == 0 and isinstance(data, dict) and err == ""
    assert names(data["editable_definitions"]) == [TARGET, ORACLE]
    assert HARNESS in data["protected_files"] and DRIVER in data["protected_files"]


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_name_another_approved_program_defines_is_listed_per_program(capsys, tmp_path):
    project = write_project(tmp_path / "p", driver=STRONG_ORACLE_DRIVER)
    rc, definitions = review_json(capsys, project)
    assert rc == 0 and definitions["complete"] is True and names(definitions) == [TARGET, ORACLE]
    assert entry(definitions, ORACLE)["used_by"] == [HARNESS_LABEL] and entry(definitions, ORACLE)["replaceable_in"] == []
    rc, text, _ = review(capsys, project)
    assert "no approved file linked into that program defines" in text and "in that program only" in text
    assert not any(claim in text for claim in OLD_OVERSTRONG_CLAIMS)


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_driver_assembler_include_of_an_editable_file_is_not_read(capsys, tmp_path):
    project = write_project(tmp_path / "p", harness=OWN_ORACLE_HARNESS, driver=ASM_INCLUDE_DRIVER)
    rc, definitions = review_json(capsys, project)
    assert rc == TOOL_ERROR_EXIT and definitions["complete"] is False
    assert program(definitions, DRIVER_LABEL)["reason"] == (
        f"includes the editable file {SOURCE}: {approved_programs.EDITABLE_CONSEQUENCE}"
    )
    assert program(definitions, HARNESS_LABEL)["read"] is True


def test_replaceable_row_says_replace_or_clash():
    reading = ProgramReading(DRIVER_LABEL, ProgramTool.NATIVE, frozenset({TARGET}), replaceable=frozenset({ORACLE}))
    text = "\n".join(definitions_lines(classified_definitions(TARGET, [reading], {}, {})))
    assert WEAK_ORACLE_ROW in text.splitlines()
    assert "may replace the driver's own or clash with it" in text and "unique, indirect, absolute" in text
    assert not any(claim in text for claim in OLD_OVERSTRONG_CLAIMS)


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_harness_steps_use_the_review_step_cap_not_the_verify_timeout(monkeypatch, tmp_path):
    project = write_project(tmp_path / "p", spec_edits=LONG_VERIFY_TIMEOUT)
    spec = load_spec(project.spec)
    assert spec.verification is not None and spec.verification.timeout_s > REVIEW_STEP_CAP_S
    shown = protected_file_hashes(spec, Workspace(project.root))
    original = BackendContext.run
    seen = []

    def recording_run(self, argv, *, limits, **kwargs):
        seen.append((Path(argv[0]).name, limits.timeout_s))
        return original(self, argv, limits=limits, **kwargs)

    monkeypatch.setattr(BackendContext, "run", recording_run)
    definitions = approved_program_definitions(spec, project.root, shown, VerifyOptions())
    assert definitions.complete
    cbmc_steps = [timeout for tool, timeout in seen if tool.startswith("cbmc")]
    assert cbmc_steps and max(timeout for _, timeout in seen) <= REVIEW_STEP_CAP_S


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_hash_check_runs_after_the_placeholders_are_written(monkeypatch, tmp_path):
    project = write_project(tmp_path / "p")
    spec = load_spec(project.spec)
    shown = protected_file_hashes(spec, Workspace(project.root))
    write_placeholders = approved_programs._write_placeholders

    def placeholders_over_a_protected_file(spec, snapshot):
        write_placeholders(spec, snapshot)
        (snapshot / HARNESS).write_text("int clobbered;\n", encoding="utf-8")

    monkeypatch.setattr(approved_programs, "_write_placeholders", placeholders_over_a_protected_file)
    definitions = approved_program_definitions(spec, project.root, shown, VerifyOptions())
    assert definitions.programs and all(not view.read for view in definitions.programs)
    assert all(view.reason.startswith(f"{HARNESS} changed while it was read") for view in definitions.programs)


def _library_budget_reason() -> str:
    used = approved_programs.LIBRARY_BUDGET_USED.format(budget=approved_programs.REVIEW_BUDGET_S)
    return f"{approved_programs.CLASSIFIER_FAILED}: {used}"


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_budget_used_after_every_program_was_read_names_the_library_step(monkeypatch, tmp_path):
    project = write_project(tmp_path / "p")
    spec = load_spec(project.spec)
    shown = protected_file_hashes(spec, Workspace(project.root))
    clock = _FakeClock()
    driver = approved_programs._Reader.driver

    def driver_then_late(reader, program):
        found = driver(reader, program)
        clock.now = FAKE_LATER_S
        return found

    monkeypatch.setattr(approved_programs._Reader, "driver", driver_then_late)
    definitions = approved_program_definitions(spec, project.root, shown, VerifyOptions(), ReviewLimits(clock=clock))
    assert [(view.read, view.reason) for view in definitions.programs] == [(False, _library_budget_reason())] * 2
    assert not any("before this was read" in view.reason for view in definitions.programs)


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_library_step_cut_by_the_budget_names_the_library_step(monkeypatch, tmp_path):
    project = write_project(tmp_path / "p")
    spec = load_spec(project.spec)
    shown = protected_file_hashes(spec, Workspace(project.root))

    def collection_cut_by_the_budget(ctx, *args):
        ctx.budget_hit = True
        collection = InterfaceCollection(expected_units=())
        collection.timeouts.append("clang -E timed out")
        return collection

    monkeypatch.setattr(approved_programs, "collect_approved_library_facts", collection_cut_by_the_budget)
    definitions = approved_program_definitions(spec, project.root, shown, VerifyOptions())
    assert [(view.read, view.reason) for view in definitions.programs] == [(False, _library_budget_reason())] * 2
