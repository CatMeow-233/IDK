from __future__ import annotations

from pathlib import Path

import pytest
from integrity_support import compiled_integrity
from interface_support import HARNESS_TEXT, LOOP_SOURCE, SOURCE, InterfaceProject, messages

from leanc.backends import c_interface
from leanc.backends.c_interface import TRUSTED_VIEWS, TrustedFile, TrustedView, trusted_preprocess_argv
from leanc.foundation.models import StageResult
from leanc.foundation.status import Outcome
from leanc.rules.c_symbols import LibraryReason, library_reasons, protected_interface
from leanc.specs.loader import load_spec
from leanc.toolchain.context import VerifyOptions, make_context

INDUCTIVE_HARNESS = "harness/nocase_inductive.c"
CONTRACTS = "inductive/loops.json"
INDUCTIVE_SECTION = f"inductive:\n  harness: {INDUCTIVE_HARNESS}\n  contracts: {CONTRACTS}\n  functions: [eq_nocase]\n"
STRINGS_INCLUDE = "#include <strings.h>\n"
STRICT_ONLY_STRINGS = "#ifdef __STRICT_ANSI__\n#include <strings.h>\n#endif\n"
GNU_ONLY_STRINGS = "#ifndef __STRICT_ANSI__\n#include <strings.h>\n#endif\n"
BOUNDED_HARNESS_WITHOUT_STRINGS = HARNESS_TEXT.replace(STRINGS_INCLUDE, "")
HEADER_WITH_FFS = """#ifndef NOCASE_H
#define NOCASE_H
#include <stddef.h>
int ffs(int value);
int eq_nocase(const char *x, const char *y, size_t len);
#endif
"""
FFS_DEFINITION = "\nint ffs(int value) { return value; }\n"
FFS_OVERRIDE_MARKER = "defines external symbol 'ffs', which is a library name ("
UNLISTED_NAME = "adler32"


def _context(tmp_path: Path, inductive_harness: str):
    project = InterfaceProject(
        header=HEADER_WITH_FFS, sources={SOURCE: LOOP_SOURCE + FFS_DEFINITION}, harness=BOUNDED_HARNESS_WITHOUT_STRINGS
    )
    root = tmp_path / "project"
    spec_file = project.write(root)
    spec_file.write_text(spec_file.read_text() + INDUCTIVE_SECTION)
    (root / INDUCTIVE_HARNESS).write_text(inductive_harness)
    (root / CONTRACTS).parent.mkdir(parents=True, exist_ok=True)
    (root / CONTRACTS).write_text('{"loops": []}\n')
    return make_context(load_spec(spec_file), root, tmp_path / "run", VerifyOptions())


def _ffs_reasons(result: StageResult) -> list[str]:
    found = [m for m in messages(result, "SYMBOL_OVERRIDE") if FFS_OVERRIDE_MARKER in m]
    return [m.split(FFS_OVERRIDE_MARKER, 1)[1].split("): the definition", 1)[0] for m in found]


@pytest.mark.parametrize("include", [STRINGS_INCLUDE, STRICT_ONLY_STRINGS, GNU_ONLY_STRINGS])
def test_a_system_header_only_the_inductive_harness_includes_gives_library_names(needs_clang, tmp_path, include):
    harness = HARNESS_TEXT.replace(STRINGS_INCLUDE, include)
    result = compiled_integrity(_context(tmp_path, harness))
    assert result.outcome is Outcome.FAIL
    assert _ffs_reasons(result) == [LibraryReason.INDUCTIVE_HARNESS_SYSTEM_HEADER.value]
    assert result.details["interface"]["library_sources"]["inductive_harness"] > 0


def test_without_the_inductive_harness_among_the_trusted_files_its_headers_are_not_read(needs_clang, tmp_path, monkeypatch):
    trusted_files = c_interface._trusted_files

    def without_inductive_harness(ctx):
        files = trusted_files(ctx)
        del files[TrustedFile.INDUCTIVE_HARNESS]
        return files

    monkeypatch.setattr(c_interface, "_trusted_files", without_inductive_harness)
    result = compiled_integrity(_context(tmp_path, HARNESS_TEXT))
    assert _ffs_reasons(result) == [LibraryReason.GLIBC.value]


def test_a_missing_inductive_harness_stops_the_integrity_gate(needs_clang, tmp_path):
    ctx = _context(tmp_path, HARNESS_TEXT)
    (ctx.snapshot_dir / INDUCTIVE_HARNESS).unlink()
    result = compiled_integrity(ctx)
    assert result.outcome is Outcome.ERROR
    assert f"inductive harness {INDUCTIVE_HARNESS} is missing from the snapshot" in result.summary


def test_the_inductive_harness_is_read_in_the_views_of_the_verification_harness(needs_clang, tmp_path):
    ctx = _context(tmp_path, HARNESS_TEXT)
    assert c_interface._trusted_files(ctx)[TrustedFile.INDUCTIVE_HARNESS] == INDUCTIVE_HARNESS
    assert TRUSTED_VIEWS[TrustedFile.INDUCTIVE_HARNESS] == TRUSTED_VIEWS[TrustedFile.HARNESS]
    bounded = trusted_preprocess_argv("clang", ctx, INDUCTIVE_HARNESS, TrustedFile.HARNESS, TrustedView.CBMC_GNU_MODE)
    inductive = trusted_preprocess_argv("clang", ctx, INDUCTIVE_HARNESS, TrustedFile.INDUCTIVE_HARNESS, TrustedView.CBMC_GNU_MODE)
    assert inductive == bounded


def test_a_spec_without_inductive_section_names_no_inductive_harness(needs_clang, tmp_path):
    root = tmp_path / "project"
    spec_file = InterfaceProject().write(root)
    ctx = make_context(load_spec(spec_file), root, tmp_path / "run", VerifyOptions())
    assert TrustedFile.INDUCTIVE_HARNESS not in c_interface._trusted_files(ctx)


def test_a_name_only_the_inductive_harness_headers_declare_is_a_library_name():
    names = frozenset({UNLISTED_NAME})
    assert UNLISTED_NAME not in library_reasons({}, frozenset(), frozenset(), frozenset(), frozenset())
    reasons = library_reasons({}, frozenset(), frozenset(), frozenset(), frozenset(), names)
    assert reasons[UNLISTED_NAME] == LibraryReason.INDUCTIVE_HARNESS_SYSTEM_HEADER.value
    interface = protected_interface({}, frozenset(), frozenset(), inductive_harness_system=names)
    assert interface.library[UNLISTED_NAME] == LibraryReason.INDUCTIVE_HARNESS_SYSTEM_HEADER.value


def test_the_verification_harness_reason_comes_first_when_both_harnesses_declare_a_name():
    names = frozenset({UNLISTED_NAME})
    reasons = library_reasons({}, names, names, frozenset(), frozenset(), names)
    assert reasons[UNLISTED_NAME] == LibraryReason.HARNESS_SYSTEM_HEADER.value
