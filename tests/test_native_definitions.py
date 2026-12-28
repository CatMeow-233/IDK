from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from integrity_support import compiled_integrity
from interface_support import DEFAULT_FLAGS, DRIVER_TEXT, HARNESS_TEXT, SOURCE, InterfaceProject, messages, rules

from leanc.backends import c_interface
from leanc.backends.native_definitions import NATIVE_COMPILE, NATIVE_SYMBOLS, SymbolPlace, driver_symbols
from leanc.backends.sanitizer import driver_object
from leanc.foundation.models import StageResult
from leanc.foundation.status import Outcome
from leanc.rules.c_symbols import (
    LibraryReason,
    SymbolInterface,
    check_object_symbols,
)
from leanc.specs.loader import load_spec
from leanc.toolchain.context import BackendContext, VerifyOptions, make_context

REPO = Path(__file__).resolve().parent.parent
SPEC = REPO / "examples" / "safe_array_get" / "spec.yaml"
TARGET = "safe_array_get"
TEST_DRIVER = "the test driver tests/t.c"
VECTOR_DRIVER = "the Lean vector driver tests/v.c"
EQ_DRIVER = "the test driver tests/test_nocase.c"
DRIVER_LIMIT_S = 611.0
HEADER_FILE = "include/api.h"
PROJECT_NAME = "proj_note"
HOOK = "__proj_trace"
EDITABLE_DECLARED_HOOK = "__proj_run"
LIBRARY_HELPER = "strncasecmp"
CALLED_PROJECT_NAME = "proj_called"
NOTE_HEADER = """#ifndef NOCASE_H
#define NOCASE_H
#include <stddef.h>
void nocase_note(int v);
int eq_nocase(const char *x, const char *y, size_t len);
#endif
"""
NOTE_SOURCE = """#include "nocase.h"
int eq_nocase(const char *x, const char *y, size_t len)
{
    nocase_note((int)len);
    for (size_t i = 0; i < len; i++) {
        if (x[i] != y[i]) return 0;
        if (x[i] == '\\0') return 1;
    }
    return 1;
}
"""
HOOK_HEADER = """#ifndef NOCASE_H
#define NOCASE_H
#include <stddef.h>
void __nocase_trace(int v);
#define NOCASE_TRACE(v) __nocase_trace(v)
int eq_nocase(const char *x, const char *y, size_t len);
#endif
"""
HOOK_SOURCE = NOTE_SOURCE.replace("nocase_note((int)len);", "NOCASE_TRACE((int)len);")
HOOK_PROTOTYPE = "void __nocase_trace(int v);\n"
MACRO_ONLY_HEADER = HOOK_HEADER.replace(HOOK_PROTOTYPE, "")
FILE_SCOPE_DECLARATION_SOURCE = HOOK_SOURCE.replace('#include "nocase.h"\n', '#include "nocase.h"\n' + HOOK_PROTOTYPE)
BLOCK_SCOPE_DECLARATION_SOURCE = HOOK_SOURCE.replace("{\n    NOCASE_TRACE", "{\n    " + HOOK_PROTOTYPE + "    NOCASE_TRACE")
NOTE_DEFINITION = '#include "nocase.h"\nvoid nocase_note(int v) { (void)v; }\n'
HOOK_DEFINITION = '#include "nocase.h"\nvoid __nocase_trace(int v) { (void)v; }\n'
EQ_ONLY_HEADER = """#ifndef NOCASE_H
#define NOCASE_H
#include <stddef.h>
int eq_nocase(const char *x, const char *y, size_t len);
#endif
"""
EQ_ONLY_SOURCE = NOTE_SOURCE.replace("    nocase_note((int)len);\n", "")
TESTS_BLOCK_START = "tests:\n"
TESTS_BLOCK_END = "verification:\n"
BROKEN_DRIVER = DRIVER_TEXT.replace("return 2;\n}", "return 2\n}")
NM_HEADER = """

Symbols from driver.o:

Name                  Value           Class        Type         Size             Line  Section
"""
NM_LISTING = NM_HEADER + """main                |0000000000000008|   T  |              FUNC|0000000000000010|     |.text
weak_def            |0000000000000018|   W  |              FUNC|0000000000000010|     |.text
common_def          |0000000000000004|   C  |            OBJECT|0000000000000004|     |*COM*
local_def           |0000000000000000|   t  |              FUNC|0000000000000008|     |.text
imported            |                |   U  |            NOTYPE|                |     |*UND*
data_def            |0000000000000000|   D  |            OBJECT|0000000000000004|     |.data.data_def
"""


@pytest.fixture
def spec():
    return load_spec(SPEC)


def _interface(native, library=None, header_called=frozenset()):
    library = library or {HOOK: LibraryReason.RESERVED.value, LIBRARY_HELPER: LibraryReason.CBMC_MODEL.value}
    return SymbolInterface(
        project_api=frozenset({TARGET, PROJECT_NAME, CALLED_PROJECT_NAME}),
        library=library,
        header_called=frozenset(header_called),
        header_declared=frozenset({TARGET, PROJECT_NAME, CALLED_PROJECT_NAME, HOOK, LIBRARY_HELPER}),
        declared_in={PROJECT_NAME: HEADER_FILE, HOOK: HEADER_FILE},
        native_definitions=native,
    )


def _found(spec, name, interface, elsewhere=frozenset()):
    return check_object_symbols(spec, "src/x.c", [(name, "U")], interface=interface, defined_elsewhere=set(elsewhere))


def test_project_name_is_admitted_without_a_native_program(spec):
    assert _found(spec, PROJECT_NAME, _interface({})) == []


def test_project_name_no_driver_defines_is_a_dangerous_import(spec):
    found = _found(spec, PROJECT_NAME, _interface({TEST_DRIVER: frozenset({"main"})}))
    assert [violation.rule for violation in found] == ["DANGEROUS_IMPORT"]
    message = found[0].message
    assert f"imports '{PROJECT_NAME}', which {HEADER_FILE} declares" in message
    assert f"neither another editable file nor {TEST_DRIVER} defines it" in message and "system library" in message
    assert "define it in an editable file" in message and "leanc spec approve" in message and f"define it in {TEST_DRIVER}" in message


def test_project_name_every_driver_defines_is_admitted(spec):
    native = {TEST_DRIVER: frozenset({PROJECT_NAME}), VECTOR_DRIVER: frozenset({PROJECT_NAME, "main"})}
    assert _found(spec, PROJECT_NAME, _interface(native)) == []


def test_only_the_drivers_that_lack_the_name_are_named(spec):
    native = {TEST_DRIVER: frozenset({PROJECT_NAME}), VECTOR_DRIVER: frozenset({"main"})}
    message = _found(spec, PROJECT_NAME, _interface(native))[0].message
    assert VECTOR_DRIVER in message and TEST_DRIVER not in message


def test_another_editable_definition_comes_first(spec):
    assert _found(spec, PROJECT_NAME, _interface({TEST_DRIVER: frozenset()}), elsewhere={PROJECT_NAME}) == []


def test_reserved_header_hook_needs_a_driver_definition(spec):
    found = _found(spec, HOOK, _interface({TEST_DRIVER: frozenset({"main"})}, header_called={HOOK}))
    assert [violation.rule for violation in found] == ["DANGEROUS_IMPORT"]
    assert "verification harness so that CBMC has a body for it" in found[0].message
    assert "stop using the protected header's macro" in found[0].message
    assert _found(spec, HOOK, _interface({TEST_DRIVER: frozenset({HOOK})}, header_called={HOOK})) == []


def test_reserved_name_only_editable_code_declares_needs_a_driver_definition(spec):
    called = {EDITABLE_DECLARED_HOOK}
    found = _found(spec, EDITABLE_DECLARED_HOOK, _interface({TEST_DRIVER: frozenset({"main"})}, header_called=called))
    assert [violation.rule for violation in found] == ["DANGEROUS_IMPORT"]
    message = found[0].message
    assert "calls and no protected header declares at file scope, but neither" in message
    assert f"neither another editable file nor {TEST_DRIVER} defines it" in message
    assert "stop using the protected header's macro" in message and HEADER_FILE not in message
    defined = _interface({TEST_DRIVER: frozenset({EDITABLE_DECLARED_HOOK})}, header_called=called)
    assert _found(spec, EDITABLE_DECLARED_HOOK, defined) == []
    assert _found(spec, EDITABLE_DECLARED_HOOK, _interface({}, header_called=called)) == []


def test_reserved_library_name_through_a_header_macro_stays_admitted(spec):
    library = {"__errno_location": LibraryReason.UNIT_SYSTEM_HEADER.value}
    interface = _interface({TEST_DRIVER: frozenset()}, library=library, header_called={"__errno_location"})
    assert _found(spec, "__errno_location", interface) == []


@pytest.mark.parametrize("name", [LIBRARY_HELPER, CALLED_PROJECT_NAME])
def test_other_header_called_names_stay_admitted(spec, name):
    assert _found(spec, name, _interface({TEST_DRIVER: frozenset()}, header_called={name})) == []


def _defining(spec, name, replaceable):
    interface = replace(_interface({}), native_replaceable={TEST_DRIVER: frozenset(replaceable), VECTOR_DRIVER: frozenset()})
    return check_object_symbols(spec, "src/x.c", [(name, "T")], interface=interface, defined_elsewhere=set())


@pytest.mark.parametrize("name, fix", [(PROJECT_NAME, "can remove the definition; otherwise the fix"), (TARGET, "cannot fix it; the fix")])
def test_an_editable_definition_of_a_weak_or_common_driver_name_is_refused(spec, name, fix):
    found = _defining(spec, name, {name})
    assert [violation.rule for violation in found] == ["SYMBOL_OVERRIDE"]
    message = found[0].message
    assert f"'{name}', which {TEST_DRIVER} defines as a weak or common symbol" in message and VECTOR_DRIVER not in message
    assert f"An edit of the editable files {fix}" in message and "leanc spec approve" in message
    assert _defining(spec, name, {CALLED_PROJECT_NAME}) == []


def test_driver_symbols_keep_the_place_of_every_external_definition():
    symbols = driver_symbols(NM_LISTING, "elf")
    assert symbols is not None
    assert symbols.defined == {"main", "weak_def", "common_def", "data_def"} == set(symbols.placed)
    assert symbols.replaceable == {"weak_def", "common_def"} and symbols.needed == {"imported"}
    assert symbols.placed["weak_def"] == SymbolPlace(".text", 0x18) and symbols.placed["common_def"].section == "*COM*"


@pytest.mark.parametrize("listing", ["", NM_LISTING + "not a symbol line\n", NM_LISTING.replace(NM_HEADER, ""), NM_LISTING.replace("|0000000000000018|", "|----------------|")])
def test_an_unreadable_symbol_listing_is_not_read(listing):
    assert driver_symbols(listing, "elf") is None


def _without_tests(spec_file: Path) -> None:
    text = spec_file.read_text()
    start, end = text.index(TESTS_BLOCK_START), text.index(TESTS_BLOCK_END)
    spec_file.write_text((text[:start] + text[end:]).replace("gates: [compile, sanitizer, cbmc]", "gates: [compile, cbmc]"))


def _integrity(
    tmp_path: Path, project: InterfaceProject, without_tests: bool = False, compile_timeout_s: float | None = None
) -> StageResult:
    root = tmp_path / "project"
    spec_file = project.write(root)
    if without_tests:
        _without_tests(spec_file)
    spec = load_spec(spec_file)
    spec.compile.timeout_s = compile_timeout_s or spec.compile.timeout_s
    return compiled_integrity(make_context(spec, root, tmp_path / "run", VerifyOptions()))


def _native_runs(result: StageResult) -> list[str]:
    argv = result.details["interface"]["argv"]
    return [label for label in argv if label.startswith((NATIVE_COMPILE, NATIVE_SYMBOLS))]


def _note_project(driver: str = DRIVER_TEXT, harness: str = HARNESS_TEXT) -> InterfaceProject:
    return InterfaceProject(header=NOTE_HEADER, sources={SOURCE: NOTE_SOURCE}, driver=driver, harness=harness)


def test_header_declared_function_the_driver_defines_passes(needs_clang, tmp_path):
    result = _integrity(tmp_path, _note_project(driver=NOTE_DEFINITION + DRIVER_TEXT, harness=NOTE_DEFINITION + HARNESS_TEXT))
    assert result.outcome is Outcome.PASS, result.summary
    assert len(_native_runs(result)) == 2, _native_runs(result)


@pytest.mark.parametrize("definition", ["__attribute__((weak)) void nocase_note(int v) { (void)v; }\n", '#include "nocase.h"\n__typeof__(nocase_note) nocase_note __attribute__((weak, alias("noted")));\nvoid noted(int v) { (void)v; }\n'], ids=["weak", "weak-alias"])
def test_an_editable_definition_replaces_a_weak_driver_definition(needs_clang, tmp_path, definition):
    source = NOTE_SOURCE + "void nocase_note(int v) { (void)v; }\n"
    project = InterfaceProject(header=NOTE_HEADER, sources={SOURCE: source}, driver=definition + DRIVER_TEXT)
    result = _integrity(tmp_path, project)
    assert result.outcome is Outcome.FAIL and rules(result) == {"SYMBOL_OVERRIDE"}, result.summary
    assert "'nocase_note', which the test driver tests/test_nocase.c defines as a weak or common symbol" in messages(result, "SYMBOL_OVERRIDE")[0]


@pytest.mark.parametrize(
    "definition, flags, why",
    [
        ("__attribute__((common)) const int nocase_limits[8];", (), "attribute 'common' is not allowed"),
        ("int nocase_marks[8];", ("-fcommon",), "common definition of 'nocase_marks' is not allowed"), ("int nocase_marks[8];", (), None),
        ("int nocase_marks[8] = {0};", ("-fcommon",), None),
    ],
)
def test_a_definition_that_the_linker_drops_for_another_one_is_refused(needs_clang, tmp_path, definition, flags, why):
    header = EQ_ONLY_HEADER.replace("#include <stddef.h>", "#include <stddef.h>\nextern const int nocase_limits[];\nextern int nocase_marks[];")
    project = InterfaceProject(header=header, sources={SOURCE: f"{EQ_ONLY_SOURCE}{definition}\n"}, flags=(*DEFAULT_FLAGS, *flags))
    result = _integrity(tmp_path, project)
    assert result.outcome is (Outcome.FAIL if why else Outcome.PASS), result.summary
    assert why is None or [why in message for message in messages(result, "SYMBOL_OVERRIDE")] == [True]


def test_header_declared_function_no_one_defines_is_a_dangerous_import(needs_clang, tmp_path):
    result = _integrity(tmp_path, _note_project(harness=NOTE_DEFINITION + HARNESS_TEXT))
    assert result.outcome is Outcome.FAIL and rules(result) == {"DANGEROUS_IMPORT"}, result.summary
    found = messages(result, "DANGEROUS_IMPORT")
    assert len(found) == 1 and "neither another editable file nor the test driver tests/test_nocase.c defines it" in found[0]
    assert "include/nocase.h declares" in found[0], found


def test_reserved_hook_through_a_header_macro_needs_the_driver(needs_clang, tmp_path):
    harness = HOOK_DEFINITION + HARNESS_TEXT
    defined = _integrity(tmp_path / "defined", InterfaceProject(header=HOOK_HEADER, sources={SOURCE: HOOK_SOURCE}, driver=HOOK_DEFINITION + DRIVER_TEXT, harness=harness))
    assert defined.outcome is Outcome.PASS, defined.summary
    missing = _integrity(tmp_path / "missing", InterfaceProject(header=HOOK_HEADER, sources={SOURCE: HOOK_SOURCE}, harness=harness))
    assert missing.outcome is Outcome.FAIL and rules(missing) == {"DANGEROUS_IMPORT"}, missing.summary
    assert "'__nocase_trace'" in messages(missing, "DANGEROUS_IMPORT")[0]


@pytest.mark.parametrize("source", [FILE_SCOPE_DECLARATION_SOURCE, BLOCK_SCOPE_DECLARATION_SOURCE], ids=["file-scope", "block-scope"])
def test_reserved_hook_only_editable_code_declares_needs_the_driver(needs_clang, tmp_path, source):
    assert HOOK_PROTOTYPE not in MACRO_ONLY_HEADER and source.count(HOOK_PROTOTYPE) == 1
    harness = HOOK_DEFINITION.replace('#include "nocase.h"\n', "") + HARNESS_TEXT
    driver = HOOK_DEFINITION.replace('#include "nocase.h"\n', "") + DRIVER_TEXT
    missing = _integrity(tmp_path / "missing", InterfaceProject(header=MACRO_ONLY_HEADER, sources={SOURCE: source}, harness=harness))
    assert missing.outcome is Outcome.FAIL and rules(missing) == {"DANGEROUS_IMPORT"}, missing.summary
    found = messages(missing, "DANGEROUS_IMPORT")
    assert len(found) == 1 and "'__nocase_trace'" in found[0] and "no protected header declares at file scope" in found[0], found
    assert len(_native_runs(missing)) == 2, _native_runs(missing)
    defined = _integrity(tmp_path / "defined", InterfaceProject(header=MACRO_ONLY_HEADER, sources={SOURCE: source}, driver=driver, harness=harness))
    assert defined.outcome is Outcome.PASS, defined.summary


def test_a_spec_without_a_native_program_runs_nothing_extra(needs_clang, tmp_path):
    result = _integrity(tmp_path, _note_project(harness=NOTE_DEFINITION + HARNESS_TEXT), without_tests=True)
    assert result.outcome is Outcome.PASS, result.summary
    assert _native_runs(result) == [] and result.details["interface"]["native_definitions"]["collected"] == c_interface.NO_NATIVE_PROGRAM


def test_a_driver_is_read_when_no_header_name_needs_it(needs_clang, tmp_path):
    result = _integrity(tmp_path, InterfaceProject(header=EQ_ONLY_HEADER, sources={SOURCE: EQ_ONLY_SOURCE}))
    assert result.outcome is Outcome.PASS, result.summary
    assert len(_native_runs(result)) == 2 and list(result.details["interface"]["native_definitions"]["collected"]) == [EQ_DRIVER]


def test_a_driver_that_does_not_compile_is_an_error(needs_clang, tmp_path):
    result = _integrity(tmp_path, _note_project(driver=NOTE_DEFINITION + BROKEN_DRIVER, harness=NOTE_DEFINITION + HARNESS_TEXT))
    assert result.outcome is Outcome.ERROR, result.summary
    assert f"{NATIVE_COMPILE} of the test driver tests/test_nocase.c failed" in result.summary, result.summary


def test_the_driver_compile_has_the_time_limit_of_the_spec(needs_clang, tmp_path, monkeypatch):
    run = BackendContext.run

    def stopped_at_its_limit(ctx, argv, *, limits, **rest):
        proc = run(ctx, argv, limits=limits, **rest)
        compiles_the_driver = "-c" in argv and "tests/test_nocase.c" in argv
        return replace(proc, exit_code=None, timed_out=limits.timeout_s == DRIVER_LIMIT_S) if compiles_the_driver else proc

    monkeypatch.setattr(BackendContext, "run", stopped_at_its_limit)
    project = InterfaceProject(header=EQ_ONLY_HEADER, sources={SOURCE: EQ_ONLY_SOURCE})
    result = _integrity(tmp_path, project, compile_timeout_s=DRIVER_LIMIT_S)
    assert result.outcome is Outcome.TIMEOUT, result.summary
    assert f"{NATIVE_COMPILE} of {EQ_DRIVER} timed out after {DRIVER_LIMIT_S:g} s (compile.timeout_s" in result.summary


def test_an_nm_that_fails_is_an_error(needs_clang, tmp_path, monkeypatch):
    monkeypatch.setattr(driver_object, "driver_symbols_argv", lambda nm, output, fmt: [nm, "--leanc-no-such-option", str(output)])
    result = _integrity(tmp_path, _note_project(driver=NOTE_DEFINITION + DRIVER_TEXT, harness=NOTE_DEFINITION + HARNESS_TEXT))
    assert result.outcome is Outcome.ERROR, result.summary
    assert f"{NATIVE_SYMBOLS} of the test driver tests/test_nocase.c failed" in result.summary, result.summary


def test_an_unreadable_nm_listing_is_an_error(needs_clang, tmp_path, monkeypatch):
    monkeypatch.setattr(driver_object, "driver_symbols", lambda listing, fmt: None)
    result = _integrity(tmp_path, _note_project(driver=NOTE_DEFINITION + DRIVER_TEXT, harness=NOTE_DEFINITION + HARNESS_TEXT))
    assert result.outcome is Outcome.ERROR and "printed lines Lean C cannot read" in result.summary, result.summary
