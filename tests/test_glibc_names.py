from __future__ import annotations

import json
import subprocess

import pytest
from scripts import glibc_exports, glibc_names

from leanc.lang.clang_ast import UnitAstFacts
from leanc.rules.c_symbols import LibraryReason, protected_interface
from leanc.rules.glibc_names import GLIBC_NAMES, GLIBC_NAMES_LIBRARIES, GLIBC_NAMES_SCANNED_HEADERS, GLIBC_NAMES_VERSION
from leanc.toolchain.tools import find_clang, find_tool

NO_COMPILER = "clang, gcc and nm are required to regenerate the glibc name pin; this test never skips"
FAKE_DUMP = {
    "inner": [
        {"kind": "FunctionDecl", "name": "memrchr"},
        {"kind": "VarDecl", "name": "optarg", "storageClass": "extern"},
        {"kind": "FunctionDecl", "name": "__builtin_memcpy", "isImplicit": True},
        {"kind": "TypedefDecl", "name": "size_t"},
        {"kind": "RecordDecl", "name": "stat"},
        {"kind": "FunctionDecl", "name": ""},
    ]
}
MISSING_HEADER = "leanc_no_such_header.h"
SELF_CONTAINED_HEADER = "stdio.h"
NOT_SELF_CONTAINED_HEADER = "sys/vm86.h"
GCC_ONLY_NAMES = {"ilogbf128", "strfromf128", "strtof128", "sinf128"}
PRE_C11_XOPEN_NAMES = {"gets", "bsd_signal"}
EXPORT_ONLY_NAMES = {"capset", "ruserpass", "arch_prctl", "h_errlist", "pivot_root", "re_max_failures"}
MISSING_LIBRARY = "libleanc_no_such_library.so.9"
FAKE_EXPORTS = """0000000000000000 A GLIBC_2.2.5
0000000000001000 T memcpy@@GLIBC_2.14
0000000000001100 T memcpy@GLIBC_2.2.5
0000000000001200 T old_only@GLIBC_2.2.5
0000000000001300 W weak_default@@GLIBC_2.2.5
0000000000001400 i ifunc_default@@GLIBC_2.2.5
0000000000001500 T unversioned
"""
TOOL_FAILURES = [subprocess.TimeoutExpired(["clang"], glibc_names.SCAN_TIMEOUT_S), FileNotFoundError(2, "no such compiler")]


def _compilers() -> tuple[str, str, str]:
    clang, gcc, nm = find_clang(), find_tool("gcc"), find_tool("nm")
    assert clang is not None and gcc is not None and nm is not None, NO_COMPILER
    return clang, gcc, nm


def test_pin_matches_this_host():
    code, lines = glibc_names.check(*_compilers())
    assert code == glibc_names.EXIT_OK, "\n".join(lines)


def test_pin_holds_the_gcc_and_pre_c11_views():
    labels = [view.label for view in glibc_names.VIEWS]
    assert any(label.startswith("gcc ") for label in labels) and any("gnu99" in label for label in labels)
    assert GCC_ONLY_NAMES | PRE_C11_XOPEN_NAMES <= GLIBC_NAMES


@pytest.mark.parametrize("view_label", [view.label for view in glibc_names.VIEWS[1:]])
def test_each_added_view_declares_names_the_others_miss(view_label):
    view = next(view for view in glibc_names.VIEWS if view.label == view_label)
    others = tuple(other for other in glibc_names.VIEWS if other is not view)
    headers = ("math.h", "stdlib.h", "stdio.h", "signal.h", "string.h")
    alone = glibc_names.regenerate(glibc_names.Compilers(*_compilers()), headers, (), (view,), ())
    rest = glibc_names.regenerate(glibc_names.Compilers(*_compilers()), headers, (), others, ())
    assert not alone.problems and not rest.problems
    assert alone.names - rest.names, view_label


@pytest.mark.parametrize("failure", TOOL_FAILURES, ids=["timeout", "oserror"])
def test_a_compiler_that_does_not_complete_is_a_scan_failure(monkeypatch, failure):
    def fail(*args, **kwargs):
        raise failure

    monkeypatch.setattr(glibc_names.subprocess, "run", fail)
    code, lines = glibc_names.check("clang", "gcc", "nm", ("string.h",), (), ())
    report = "\n".join(lines)
    assert code == glibc_names.EXIT_SCAN_FAILED, report
    assert "<string.h>" in report and type(failure).__name__ in report and "did not run to completion" in report


def test_a_missing_compiler_is_a_scan_failure():
    assert glibc_names.check(None, "gcc", "nm")[0] == glibc_names.EXIT_SCAN_FAILED
    assert glibc_names.check("clang", None, "nm")[0] == glibc_names.EXIT_SCAN_FAILED
    assert glibc_names.check("clang", "gcc", None)[0] == glibc_names.EXIT_SCAN_FAILED


def test_pin_holds_the_library_exports_view():
    assert EXPORT_ONLY_NAMES <= GLIBC_NAMES
    assert GLIBC_NAMES_LIBRARIES == glibc_exports.LIBRARIES
    clang, _, nm = _compilers()
    scan = glibc_exports.scan_exports(clang, nm)
    assert not scan.problems and EXPORT_ONLY_NAMES <= scan.names
    headers_only = glibc_names.regenerate(glibc_names.Compilers(*_compilers()), ("unistd.h",), (), glibc_names.VIEWS, ())
    assert not headers_only.problems and not EXPORT_ONLY_NAMES & headers_only.names


def test_default_version_exports_keep_default_and_unversioned_definitions_only():
    names, versioned = glibc_exports.default_version_exports(FAKE_EXPORTS)
    assert versioned and names == {"memcpy", "weak_default", "ifunc_default", "unversioned"}
    assert glibc_exports.default_version_exports("0000000000001500 T unversioned\n") == (frozenset({"unversioned"}), False)


def test_a_missing_library_is_a_scan_failure():
    clang, _, nm = _compilers()
    scan = glibc_exports.scan_exports(clang, nm, (MISSING_LIBRARY,))
    assert len(scan.problems) == 1 and MISSING_LIBRARY in scan.problems[0] and "not an existing absolute file" in scan.problems[0]
    code, lines = glibc_names.check(*_compilers(), ("string.h",), (), (MISSING_LIBRARY,))
    assert code == glibc_names.EXIT_SCAN_FAILED and MISSING_LIBRARY in "\n".join(lines)


@pytest.mark.parametrize("nm", ["/nonexistent/leanc-nm", "/bin/false"], ids=["missing-nm", "failing-nm"])
def test_an_nm_that_does_not_list_the_library_is_a_scan_failure(nm):
    clang, _, _ = _compilers()
    scan = glibc_exports.scan_exports(clang, nm, ("libc.so.6",))
    assert len(scan.problems) == 1 and "libc.so.6" in scan.problems[0] and not scan.names, scan.problems


def test_an_nm_listing_without_symbol_versions_is_a_scan_failure(tmp_path):
    clang, _, _ = _compilers()
    fake_nm = tmp_path / "nm"
    fake_nm.write_text("#!/bin/sh\necho '0000000000001500 T unversioned'\n")
    fake_nm.chmod(0o755)
    scan = glibc_exports.scan_exports(clang, str(fake_nm), ("libc.so.6",))
    assert len(scan.problems) == 1 and "no versioned symbol" in scan.problems[0], scan.problems


def test_pin_provenance():
    assert GLIBC_NAMES_VERSION == "2.39"
    assert GLIBC_NAMES_SCANNED_HEADERS == len(glibc_names.HEADERS)
    assert GLIBC_NAMES_LIBRARIES == ("libc.so.6", "libm.so.6", "libresolv.so.2")
    assert not set(glibc_names.HEADERS) & set(glibc_names.HEADERS_NOT_SELF_CONTAINED)
    assert {"memrchr", "memmem", "strcasestr", "mkfifo", "send", "pause", "glob", "_tolower", "gnu_get_libc_version"} <= GLIBC_NAMES
    assert not {"_Exit", "__errno_location", "crc32"} & GLIBC_NAMES


def test_declared_names_keeps_named_top_level_declarations_only():
    assert glibc_names.declared_names(json.dumps(FAKE_DUMP).encode()) == {"memrchr", "optarg"}


def test_pinned_names_drop_only_reserved_identifiers():
    assert glibc_names.pinned_names({"_foo", "__bar", "_Exit", "memrchr"}) == {"_foo", "memrchr"}


def test_render_round_trips():
    namespace: dict[str, object] = {}
    exec(glibc_names.render("9.99", frozenset({"b_name", "a_name"}), 3, ("libx.so.1",)), namespace)
    assert namespace["GLIBC_NAMES"] == {"a_name", "b_name"} and namespace["GLIBC_NAMES_LIBRARIES"] == ("libx.so.1",)
    assert namespace["GLIBC_NAMES_VERSION"] == "9.99" and namespace["GLIBC_NAMES_SCANNED_HEADERS"] == 3
    assert namespace["GLIBC_NAMES_SCAN"] == glibc_names.SCAN_DESCRIPTION


def test_header_list_drift_is_an_error():
    regeneration = glibc_names.regenerate(
        glibc_names.Compilers(*_compilers()), (SELF_CONTAINED_HEADER, MISSING_HEADER, NOT_SELF_CONTAINED_HEADER), (SELF_CONTAINED_HEADER, MISSING_HEADER)
    )
    problems = "\n".join(regeneration.problems)
    assert f"<{MISSING_HEADER}> is missing" in problems
    assert f"<{NOT_SELF_CONTAINED_HEADER}> no longer compiles alone" in problems
    assert f"<{SELF_CONTAINED_HEADER}> now compiles alone" in problems
    assert regeneration.version == GLIBC_NAMES_VERSION and "printf" in regeneration.names


def test_stale_pin_is_reported_with_the_difference(tmp_path, monkeypatch):
    headers = ("string.h",)
    scanned = glibc_names.regenerate(glibc_names.Compilers(*_compilers()), headers, ())
    stale = tmp_path / "glibc_names.py"
    stale.write_text(glibc_names.render(GLIBC_NAMES_VERSION, scanned.names - {"memrchr"} | {"leanc_extra"}, len(headers)))
    monkeypatch.setattr(glibc_names, "MODULE_PATH", stale)
    monkeypatch.setattr(glibc_names, "REPO", tmp_path)
    code, lines = glibc_names.check(*_compilers(), headers, ())
    assert code == glibc_names.EXIT_STALE
    assert "1 name(s) only on the host: memrchr" in lines and "1 name(s) only in the pin: leanc_extra" in lines, lines


def test_glibc_pin_is_the_last_library_source():
    unit = UnitAstFacts(frozenset({"memrchr", "strspn", "strncasecmp", "api", "__libc_system", "_Api"}), {}, frozenset(), {})
    interface = protected_interface({"src/a.c": unit}, frozenset(), frozenset())
    assert interface.project_api == {"api"}
    assert interface.library["memrchr"] == LibraryReason.GLIBC.value
    assert interface.library["strspn"] == LibraryReason.ISO_C.value
    assert interface.library["strncasecmp"] == LibraryReason.CBMC_MODEL.value
    assert interface.library["__libc_system"] == interface.library["_Api"] == LibraryReason.RESERVED.value
    assert "glibc 2.39" in LibraryReason.GLIBC.value and "_GNU_SOURCE" in LibraryReason.GLIBC.value
    assert "headers declare it" in LibraryReason.GLIBC.value and "libc.so.6, libm.so.6, libresolv.so.2) export it" in LibraryReason.GLIBC.value
