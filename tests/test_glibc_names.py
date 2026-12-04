from __future__ import annotations

import json

from scripts import glibc_names

from leanc.lang.clang_ast import UnitAstFacts
from leanc.rules.c_symbols import LibraryReason, protected_interface
from leanc.rules.glibc_names import GLIBC_NAMES, GLIBC_NAMES_SCANNED_HEADERS, GLIBC_NAMES_VERSION
from leanc.toolchain.tools import find_clang

NO_CLANG = "clang is required to regenerate the glibc name pin; this test never skips"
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


def _clang() -> str:
    clang = find_clang()
    assert clang is not None, NO_CLANG
    return clang


def test_pin_matches_this_host():
    code, lines = glibc_names.check(_clang())
    assert code == glibc_names.EXIT_OK, "\n".join(lines)


def test_pin_provenance():
    assert GLIBC_NAMES_VERSION == "2.39"
    assert GLIBC_NAMES_SCANNED_HEADERS == len(glibc_names.HEADERS)
    assert not set(glibc_names.HEADERS) & set(glibc_names.HEADERS_NOT_SELF_CONTAINED)
    assert {"memrchr", "memmem", "strcasestr", "mkfifo", "send", "pause", "glob", "_tolower"} <= GLIBC_NAMES
    assert not {"_Exit", "__errno_location", "crc32"} & GLIBC_NAMES


def test_declared_names_keeps_named_top_level_declarations_only():
    assert glibc_names.declared_names(json.dumps(FAKE_DUMP).encode()) == {"memrchr", "optarg"}


def test_pinned_names_drop_only_reserved_identifiers():
    assert glibc_names.pinned_names({"_foo", "__bar", "_Exit", "memrchr"}) == {"_foo", "memrchr"}


def test_render_round_trips():
    namespace: dict[str, object] = {}
    exec(glibc_names.render("9.99", frozenset({"b_name", "a_name"}), 3), namespace)
    assert namespace["GLIBC_NAMES"] == {"a_name", "b_name"}
    assert namespace["GLIBC_NAMES_VERSION"] == "9.99" and namespace["GLIBC_NAMES_SCANNED_HEADERS"] == 3
    assert namespace["GLIBC_NAMES_SCAN"] == glibc_names.SCAN_DESCRIPTION


def test_header_list_drift_is_an_error():
    regeneration = glibc_names.regenerate(
        _clang(), (SELF_CONTAINED_HEADER, MISSING_HEADER, NOT_SELF_CONTAINED_HEADER), (SELF_CONTAINED_HEADER, MISSING_HEADER)
    )
    problems = "\n".join(regeneration.problems)
    assert f"<{MISSING_HEADER}> is missing" in problems
    assert f"<{NOT_SELF_CONTAINED_HEADER}> no longer compiles alone" in problems
    assert f"<{SELF_CONTAINED_HEADER}> now compiles alone" in problems
    assert regeneration.version == GLIBC_NAMES_VERSION and "printf" in regeneration.names


def test_stale_pin_is_reported_with_the_difference(tmp_path, monkeypatch):
    stale = tmp_path / "glibc_names.py"
    stale.write_text(glibc_names.render(GLIBC_NAMES_VERSION, frozenset(GLIBC_NAMES - {"memrchr"} | {"leanc_extra"})))
    monkeypatch.setattr(glibc_names, "MODULE_PATH", stale)
    monkeypatch.setattr(glibc_names, "REPO", tmp_path)
    monkeypatch.setattr(glibc_names, "HEADERS", ("string.h",))
    code, lines = glibc_names.check(_clang())
    report = "\n".join(lines)
    assert code == glibc_names.EXIT_STALE
    assert "only in the pin: " in report and "leanc_extra" in report


def test_glibc_pin_is_the_last_library_source():
    unit = UnitAstFacts(frozenset({"memrchr", "strspn", "strncasecmp", "api"}), {}, frozenset(), {})
    interface = protected_interface({"src/a.c": unit}, frozenset(), frozenset())
    assert interface.project_api == {"api"}
    assert interface.library["memrchr"] == LibraryReason.GLIBC.value
    assert interface.library["strspn"] == LibraryReason.ISO_C.value
    assert interface.library["strncasecmp"] == LibraryReason.CBMC_MODEL.value
    assert "glibc 2.39" in LibraryReason.GLIBC.value and "_GNU_SOURCE" in LibraryReason.GLIBC.value
