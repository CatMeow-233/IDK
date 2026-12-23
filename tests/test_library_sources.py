from __future__ import annotations

import subprocess

import pytest
from interface_support import DRIVER_TEXT, HARNESS_TEXT, LOOP_SOURCE, SOURCE, InterfaceProject, messages

from leanc.backends import c_interface
from leanc.foundation.status import Outcome
from leanc.lang.clang_ast import implicit_builtin_names
from leanc.rules.c_symbols import LibraryReason
from leanc.toolchain.tools import find_clang

HEADER_TEMPLATE = """#ifndef NOCASE_H
#define NOCASE_H
#include <stddef.h>
{DECLARATION}
int eq_nocase(const char *x, const char *y, size_t len);
#endif
"""
STRINGS_INCLUDE = "#include <strings.h>\n"
STRICT_ONLY_STRINGS = "#ifdef __STRICT_ANSI__\n#include <strings.h>\n#endif\n"
GNU_ONLY_STRINGS = "#ifndef __STRICT_ANSI__\n#include <strings.h>\n#endif\n"
HARNESS_WITHOUT_STRINGS = HARNESS_TEXT.replace(STRINGS_INCLUDE, "")
HARNESS_WITH_STRING = HARNESS_TEXT.replace(STRINGS_INCLUDE, "#include <string.h>\n")
DRIVER_WITH_STRINGS = STRINGS_INCLUDE + DRIVER_TEXT
FFS = "int ffs(int value);"
FFS_DEFINITION = "\nint ffs(int value) { return value; }\n"
STRSPN = "size_t strspn(const char *s, const char *accept);"
STRSPN_DEFINITION = "\nsize_t strspn(const char *s, const char *accept) { (void)s; (void)accept; return 0; }\n"
STRNCASECMP = "int strncasecmp(const char *a, const char *b, size_t n);"
STRNCASECMP_DEFINITION = "\nint strncasecmp(const char *a, const char *b, size_t n) { (void)n; return *a - *b; }\n"
INDEX = "char *index(const char *s, int c);"
INDEX_DEFINITION = "\nchar *index(const char *s, int c) { (void)c; return (char *)s; }\n"
ROUNDEVEN = "double roundeven(double value);"
ROUNDEVEN_DEFINITION = "\ndouble roundeven(double value) { return value; }\n"
MEMRCHR = "void *memrchr(const void *s, int c, size_t n);"
MEMRCHR_DEFINITION = "\nvoid *memrchr(const void *s, int c, size_t n) { (void)c; (void)n; return (void *)s; }\n"
ATOI = "int atoi(const char *s);"
ATOI_CALL = '#include "nocase.h"\nint eq_nocase(const char *x, const char *y, size_t len) { return (size_t)atoi(x) == len + (size_t)atoi(y); }\n'
MEMRCHR_CALL = '#include "nocase.h"\nint eq_nocase(const char *x, const char *y, size_t len) { return memrchr(x, y[0], len) != 0; }\n'
GNU_MACRO_NAMES_HEADER = HEADER_TEMPLATE.replace("{DECLARATION}", "extern int unix;\nextern int linux;\nextern int i386;")
GNU_KEYWORD_NAMES_HEADER = HEADER_TEMPLATE.replace("{DECLARATION}", "extern int asm;\nextern int typeof;")
ILOGBF128 = "int ilogbf128(__float128 value);"
ILOGBF128_DEFINITION = "\nint ilogbf128(__float128 value) { return (int)value; }\n"
GETS = "char *gets(char *s);"
GETS_DEFINITION = "\nchar *gets(char *s) { return s; }\n"
LIBC_SYSTEM = "int __libc_system(const char *command);"
LIBC_SYSTEM_CALL = '#include "nocase.h"\nint eq_nocase(const char *x, const char *y, size_t len) { return __libc_system(x) == (int)len + *y; }\n'
PROTECTED_CHANGE_ADVICE = "need a new approval (leanc spec approve)"
EDITABLE_ONLY_ADVICE = "rename it, or make it static"
BUILTIN_PROBE_LABEL = f"{c_interface.BUILTIN_PROBE} of {c_interface.BUILTIN_PROBE_LABEL}"
UNIT_SYSTEM_HEADER_PREFIX = LibraryReason.UNIT_SYSTEM_HEADER.value.split(" ({file})")[0].format(unit=SOURCE)


def _header(declaration: str) -> str:
    return HEADER_TEMPLATE.replace("{DECLARATION}", declaration)


def _definition_reason(tmp_path, name: str, declaration: str, definition: str, **fields) -> list[str]:
    result = InterfaceProject(header=_header(declaration), sources=fields.pop("sources", {SOURCE: LOOP_SOURCE + definition}), **fields).integrity(tmp_path)
    marker = f"defines external symbol '{name}', which is a library name ("
    return [m.split(marker, 1)[1].split("): the definition", 1)[0] for m in messages(result, "SYMBOL_OVERRIDE") if marker in m]


def _import_reason(tmp_path, name: str, declaration: str, source: str) -> list[str]:
    result = InterfaceProject(header=_header(declaration), sources={SOURCE: source}).integrity(tmp_path)
    marker = f"imports '{name}': a protected header declares it, but it is a library name ("
    return [m.split(marker, 1)[1].split(") that is not", 1)[0] for m in messages(result, "DANGEROUS_IMPORT") if marker in m]


def test_c_library_list_names_the_reason_of_a_header_prototyped_import(needs_clang, tmp_path):
    assert _import_reason(tmp_path, "atoi", ATOI, ATOI_CALL) == [LibraryReason.C_LIBRARY.value]


def test_iso_c_list_names_its_reason(needs_clang, tmp_path):
    reasons = _definition_reason(tmp_path, "strspn", STRSPN, STRSPN_DEFINITION, harness=HARNESS_WITHOUT_STRINGS)
    assert reasons == [LibraryReason.ISO_C.value]


def test_cbmc_model_pin_names_its_reason(needs_clang, tmp_path):
    reasons = _definition_reason(tmp_path, "strncasecmp", STRNCASECMP, STRNCASECMP_DEFINITION)
    assert reasons == [LibraryReason.CBMC_MODEL.value]


def test_harness_language_standard_view_names_its_reason(needs_clang, tmp_path):
    harness = HARNESS_TEXT.replace(STRINGS_INCLUDE, STRICT_ONLY_STRINGS)
    reasons = _definition_reason(tmp_path, "ffs", FFS, FFS_DEFINITION, harness=harness)
    assert reasons == [LibraryReason.HARNESS_SYSTEM_HEADER.value]


def test_harness_cbmc_gnu_mode_view_names_its_reason(needs_clang, tmp_path):
    harness = HARNESS_TEXT.replace(STRINGS_INCLUDE, GNU_ONLY_STRINGS)
    reasons = _definition_reason(tmp_path, "ffs", FFS, FFS_DEFINITION, harness=harness)
    assert reasons == [LibraryReason.HARNESS_SYSTEM_HEADER.value]


def test_a_source_the_harness_enters_through_proc_is_not_called_a_system_header(needs_clang, tmp_path):
    harness = HARNESS_TEXT.replace("int main(void)", f'#include "/proc/self/cwd/{SOURCE}"\nint main(void)')
    result = InterfaceProject(sources={SOURCE: LOOP_SOURCE}, harness=harness).integrity(tmp_path)
    [message] = messages(result, "SYMBOL_OVERRIDE")
    assert f"({LibraryReason.HARNESS_SYSTEM_HEADER.value})" in message and "entered through /proc or /dev" in message


def test_driver_system_header_names_its_reason(needs_clang, tmp_path):
    reasons = _definition_reason(tmp_path, "ffs", FFS, FFS_DEFINITION, harness=HARNESS_WITHOUT_STRINGS, driver=DRIVER_WITH_STRINGS)
    assert reasons == [LibraryReason.DRIVER_SYSTEM_HEADER.value]


def test_unit_system_header_names_its_reason(needs_clang, tmp_path):
    sources = {SOURCE: STRINGS_INCLUDE + LOOP_SOURCE + FFS_DEFINITION}
    reasons = _definition_reason(tmp_path, "ffs", FFS, "", harness=HARNESS_WITHOUT_STRINGS, sources=sources)
    assert len(reasons) == 1 and reasons[0].startswith(UNIT_SYSTEM_HEADER_PREFIX + " ("), reasons


def test_unit_cbmc_gnu_mode_system_header_names_its_reason(needs_clang, tmp_path):
    sources = {SOURCE: "#include <string.h>\n" + LOOP_SOURCE + INDEX_DEFINITION}
    reasons = _definition_reason(tmp_path, "index", INDEX, "", harness=HARNESS_WITHOUT_STRINGS, sources=sources)
    assert reasons == [LibraryReason.UNIT_CBMC_SYSTEM_HEADER.value]


def test_unit_clang_builtin_names_its_reason(needs_clang, tmp_path):
    reasons = _definition_reason(tmp_path, "roundeven", ROUNDEVEN, ROUNDEVEN_DEFINITION, harness=HARNESS_WITHOUT_STRINGS)
    assert reasons == [LibraryReason.CLANG_BUILTIN.value]


def test_gnu_mode_builtin_probe_names_its_reason(needs_clang, tmp_path):
    reasons = _definition_reason(tmp_path, "index", INDEX, INDEX_DEFINITION, harness=HARNESS_WITHOUT_STRINGS)
    assert reasons == [LibraryReason.CLANG_GNU_BUILTIN.value]


def test_glibc_pin_names_its_reason_for_a_gnu_source_only_definition(needs_clang, tmp_path):
    reasons = _definition_reason(tmp_path, "memrchr", MEMRCHR, MEMRCHR_DEFINITION, harness=HARNESS_WITH_STRING)
    assert reasons == [LibraryReason.GLIBC.value]


def test_glibc_pin_names_its_reason_for_a_header_prototyped_import(needs_clang, tmp_path):
    assert _import_reason(tmp_path, "memrchr", MEMRCHR, MEMRCHR_CALL) == [LibraryReason.GLIBC.value]


def test_builtin_probe_parses_names_that_are_gnu_mode_macros(needs_clang, tmp_path):
    result = InterfaceProject(header=GNU_MACRO_NAMES_HEADER, sources={SOURCE: LOOP_SOURCE}).integrity(tmp_path)
    assert result.outcome is Outcome.PASS, result.summary


@pytest.mark.parametrize("name", ["index", "bzero"])
def test_builtin_probe_still_reports_gnu_builtins(needs_clang, name):
    flags = c_interface.BUILTIN_PROBE_FLAGS
    assert {"-undef", "-fno-gnu-keywords", "-fno-asm"} <= set(flags)
    assert name in _probe(frozenset({name, "unix", "linux", "asm", "typeof"}))


def _probe(names: frozenset[str]) -> frozenset[str]:
    argv = [find_clang(), "-std=gnu11", *c_interface.BUILTIN_PROBE_FLAGS, *c_interface.AST_DUMP_FLAGS, c_interface.STDIN_SOURCE]
    proc = subprocess.run(argv, input=c_interface.builtin_probe_text(names), capture_output=True, check=True)
    return implicit_builtin_names(proc.stdout.decode("utf-8"))


def test_failed_builtin_probe_message_names_the_probe_once(needs_clang, tmp_path, monkeypatch):
    monkeypatch.setattr(c_interface, "builtin_probe_argv", lambda *args: ["clang", "--no-such-option"])
    result = InterfaceProject(header=_header(INDEX), sources={SOURCE: LOOP_SOURCE}).integrity(tmp_path)
    assert result.outcome is Outcome.ERROR, result.summary
    assert BUILTIN_PROBE_LABEL in result.summary and " of of " not in result.summary, result.summary


@pytest.mark.parametrize(
    ("name", "declaration", "definition"),
    [("ilogbf128", ILOGBF128, ILOGBF128_DEFINITION), ("gets", GETS, GETS_DEFINITION)],
    ids=["gcc-view", "pre-c11-view"],
)
def test_glibc_pin_holds_names_clang_gnu17_does_not_see(needs_clang, tmp_path, name, declaration, definition):
    reasons = _definition_reason(tmp_path, name, declaration, definition, harness=HARNESS_WITHOUT_STRINGS)
    assert reasons == [LibraryReason.GLIBC.value]


def test_reserved_identifier_a_protected_header_declares_is_not_project_api(needs_clang, tmp_path):
    assert _import_reason(tmp_path, "__libc_system", LIBC_SYSTEM, LIBC_SYSTEM_CALL) == [LibraryReason.RESERVED.value]


def test_builtin_probe_parses_names_that_are_gnu_keywords(needs_clang, tmp_path):
    result = InterfaceProject(header=GNU_KEYWORD_NAMES_HEADER, sources={SOURCE: LOOP_SOURCE}).integrity(tmp_path)
    assert result.outcome is Outcome.PASS, result.summary


def test_header_declared_library_definition_asks_for_a_protected_change(needs_clang, tmp_path):
    result = InterfaceProject(header=_header(MEMRCHR), sources={SOURCE: LOOP_SOURCE + MEMRCHR_DEFINITION}, harness=HARNESS_WITH_STRING).integrity(tmp_path)
    found = [m for m in messages(result, "SYMBOL_OVERRIDE") if "'memrchr'" in m]
    assert len(found) == 1 and PROTECTED_CHANGE_ADVICE in found[0] and "cannot be made static" in found[0], found
    assert EDITABLE_ONLY_ADVICE not in found[0]


def test_undeclared_library_definition_keeps_the_editable_advice(needs_clang, tmp_path):
    result = InterfaceProject(header=_header(""), sources={SOURCE: LOOP_SOURCE + MEMRCHR_DEFINITION}, harness=HARNESS_WITH_STRING).integrity(tmp_path)
    found = [m for m in messages(result, "SYMBOL_OVERRIDE") if "'memrchr'" in m]
    assert len(found) == 1 and EDITABLE_ONLY_ADVICE in found[0] and PROTECTED_CHANGE_ADVICE not in found[0], found


def test_header_declared_library_import_names_the_protected_change(needs_clang, tmp_path):
    result = InterfaceProject(header=_header(MEMRCHR), sources={SOURCE: MEMRCHR_CALL}).integrity(tmp_path)
    found = [m for m in messages(result, "DANGEROUS_IMPORT") if "'memrchr'" in m]
    assert len(found) == 1 and PROTECTED_CHANGE_ADVICE in found[0] and "the harness and the test driver" in found[0], found


CAPSET = "int capset(void *hdr, const void *data);"
CAPSET_DEFINITION = "\nint capset(void *hdr, const void *data) { (void)hdr; (void)data; return 0; }\n"
CAPSET_CALL = '#include "nocase.h"\nint eq_nocase(const char *x, const char *y, size_t len) { return capset((void *)x, y) == (int)len; }\n'
RWLOCK_CLEANUP = "extern int pthread_rwlock_cleanup;"
RWLOCK_CLEANUP_DEFINITION = "\nint pthread_rwlock_cleanup = 0;\n"


def test_glibc_export_only_name_is_a_library_name_to_define(needs_clang, tmp_path):
    reasons = _definition_reason(tmp_path, "capset", CAPSET, CAPSET_DEFINITION, harness=HARNESS_WITHOUT_STRINGS)
    assert reasons == [LibraryReason.GLIBC.value]


def test_glibc_export_only_name_is_a_library_name_to_import(needs_clang, tmp_path):
    assert _import_reason(tmp_path, "capset", CAPSET, CAPSET_CALL) == [LibraryReason.GLIBC.value]


def test_cbmc_model_internal_helper_is_a_library_name_to_define(needs_clang, tmp_path):
    reasons = _definition_reason(tmp_path, "pthread_rwlock_cleanup", RWLOCK_CLEANUP, RWLOCK_CLEANUP_DEFINITION, harness=HARNESS_WITHOUT_STRINGS)
    assert reasons == [LibraryReason.CBMC_MODEL_HELPER.value]
