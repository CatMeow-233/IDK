from __future__ import annotations

import pytest
from interface_support import HARNESS_TEXT, LOOP_SOURCE, SOURCE, InterfaceProject, messages, rules

from leanc.backends import c_interface
from leanc.foundation.status import Outcome

FIFO_ALIAS_HEADER = """#ifndef NOCASE_H
#define NOCASE_H
#include <stddef.h>
#define NOCASE_FIFO_FN mkfifo
#define NOCASE_FIFO_ADDRESS ((void *)&mkfifo)
#define NOCASE_EACH_HOOK(X) X(mkfifo)
int eq_nocase(const char *x, const char *y, size_t len);
#endif
"""
FIFO_CAST = "((int (*)(const char *, unsigned int))"
FIFO_CALL_TAIL = '("other.fifo", 0600);'
EDITABLE_ALIAS_BODY = "int eq_nocase(const char *x, const char *y, size_t len) {\n{CALL}\nreturn (int)len + x[0] - y[0]; }\n"
OBJECT_REDECLARATIONS = {
    "file_scope_alias": ("extern char mkfifo[];\n", FIFO_CAST + "(void *)NOCASE_FIFO_FN)" + FIFO_CALL_TAIL),
    "block_scope_alias": ("", "extern char mkfifo[];\n" + FIFO_CAST + "(void *)NOCASE_FIFO_FN)" + FIFO_CALL_TAIL),
    "header_named_alias": ("extern char NOCASE_FIFO_FN[];\n", FIFO_CAST + "(void *)NOCASE_FIFO_FN)" + FIFO_CALL_TAIL),
    "address_alias": ("extern char mkfifo[];\n", FIFO_CAST + "NOCASE_FIFO_ADDRESS)" + FIFO_CALL_TAIL),
    "x_macro_alias": ("extern char mkfifo[];\n#define HOOK(n) " + FIFO_CAST + "(void *)n)" + FIFO_CALL_TAIL + "\n",
                      "NOCASE_EACH_HOOK(HOOK)"),
}
LIBRARY_PROTOTYPE_HEADER = """#ifndef NOCASE_H
#define NOCASE_H
#include <stddef.h>
{PROTOTYPE}
int eq_nocase(const char *x, const char *y, size_t len);
#endif
"""
STRSPN_PROTOTYPE = "size_t strspn(const char *s, const char *accept);"
STRSPN_OVERRIDE = "\nsize_t strspn(const char *s, const char *accept) { (void)s; (void)accept; return 0; }\n"
INDEX_PROTOTYPE = "char *index(const char *s, int c);"
INDEX_OVERRIDE = "\nchar *index(const char *s, int c) { (void)c; return (char *)s; }\n"
STRNCASECMP_PROTOTYPE = "int strncasecmp(const char *a, const char *b, size_t n);"
DIRECT_PROTOTYPED_CALL = '#include "nocase.h"\nint eq_nocase(const char *x, const char *y, size_t len) { return strncasecmp(x, y, len) == 0; }\n'
DEEP_SUM_TERMS = 300
REDUCED_CAP_BYTES = 8 * 1024 * 1024


def _run(tmp_path, **fields):
    return InterfaceProject(**fields).integrity(tmp_path)


def _alias_source(probe: str) -> str:
    prelude, call = OBJECT_REDECLARATIONS[probe]
    return '#include "nocase.h"\n' + prelude + EDITABLE_ALIAS_BODY.replace("{CALL}", call)


@pytest.mark.parametrize("probe", sorted(OBJECT_REDECLARATIONS))
def test_editable_object_redeclaration_does_not_turn_a_header_mention_into_an_import(needs_clang, tmp_path, probe):
    result = _run(tmp_path, header=FIFO_ALIAS_HEADER, sources={SOURCE: _alias_source(probe)})
    assert any("'mkfifo'" in m for m in messages(result, "DANGEROUS_IMPORT")), result.summary


def test_control_alias_header_without_a_use_passes(needs_clang, tmp_path):
    result = _run(tmp_path, header=FIFO_ALIAS_HEADER, sources={SOURCE: LOOP_SOURCE})
    assert result.outcome is Outcome.PASS, result.summary


@pytest.mark.parametrize("flag", ["-fno-builtin", "-ffreestanding", "-Wall"])
def test_iso_c_library_name_stays_a_library_name_whatever_the_flags(needs_clang, tmp_path, flag):
    header = LIBRARY_PROTOTYPE_HEADER.replace("{PROTOTYPE}", STRSPN_PROTOTYPE)
    harness = HARNESS_TEXT.replace("#include <strings.h>\n", "")
    result = _run(tmp_path, header=header, harness=harness, sources={SOURCE: LOOP_SOURCE + STRSPN_OVERRIDE}, flags=(flag,))
    assert any("'strspn'" in m and "ISO C17" in m for m in messages(result, "SYMBOL_OVERRIDE")), result.summary


def test_harness_names_from_cbmc_gnu_mode_are_library_names(needs_clang, tmp_path):
    header = LIBRARY_PROTOTYPE_HEADER.replace("{PROTOTYPE}", INDEX_PROTOTYPE)
    harness = HARNESS_TEXT.replace("#include <strings.h>\n", "#include <string.h>\n")
    result = _run(tmp_path, header=header, harness=harness, sources={SOURCE: LOOP_SOURCE + INDEX_OVERRIDE})
    assert any("'index'" in m and "verification harness" in m for m in messages(result, "SYMBOL_OVERRIDE")), result.summary


def test_editable_names_from_cbmc_gnu_mode_are_library_names(needs_clang, tmp_path):
    header = LIBRARY_PROTOTYPE_HEADER.replace("{PROTOTYPE}", INDEX_PROTOTYPE)
    harness = HARNESS_TEXT.replace("#include <strings.h>\n", "")
    source = "#include <string.h>\n" + LOOP_SOURCE + INDEX_OVERRIDE
    result = _run(tmp_path, header=header, harness=harness, sources={SOURCE: source})
    assert any("'index'" in m and "gnu-mode" in m for m in messages(result, "SYMBOL_OVERRIDE")), result.summary


def test_direct_call_of_a_header_prototyped_library_function_is_rejected_with_its_reason(needs_clang, tmp_path):
    header = LIBRARY_PROTOTYPE_HEADER.replace("{PROTOTYPE}", STRNCASECMP_PROTOTYPE)
    result = _run(tmp_path, header=header, sources={SOURCE: DIRECT_PROTOTYPED_CALL})
    found = messages(result, "DANGEROUS_IMPORT")
    assert any("'strncasecmp': a protected header declares it, but it is a library name" in m for m in found), result.summary
    assert "SYMBOL_OVERRIDE" not in rules(result)


def test_deeply_nested_expression_over_the_ast_cap_is_an_error_that_names_the_cause(needs_clang, tmp_path, monkeypatch):
    monkeypatch.setattr(c_interface, "INTERFACE_MAX_OUTPUT_BYTES", REDUCED_CAP_BYTES)
    terms = " + ".join(f"x[{index % 2}]" for index in range(DEEP_SUM_TERMS))
    source = LOOP_SOURCE + f"int nocase_weight(const char *x);\nint nocase_weight(const char *x) {{ return {terms}; }}\n"
    result = _run(tmp_path, sources={SOURCE: source.replace("int nocase_weight", "static int nocase_weight")})
    assert result.outcome is Outcome.ERROR, result.summary
    assert "MiB cap" in result.summary and "deeply nested expression" in result.summary, result.summary


def test_header_prototyped_gnu_builtin_is_a_library_name_without_any_system_include(needs_clang, tmp_path):
    header = LIBRARY_PROTOTYPE_HEADER.replace("{PROTOTYPE}", INDEX_PROTOTYPE)
    harness = HARNESS_TEXT.replace("#include <strings.h>\n", "")
    result = _run(tmp_path, header=header, harness=harness, sources={SOURCE: LOOP_SOURCE + INDEX_OVERRIDE}, flags=("-fno-builtin",))
    assert any("'index'" in m and "gnu mode" in m for m in messages(result, "SYMBOL_OVERRIDE")), result.summary


def _failing_argv(*args):
    return ["clang", "--no-such-option"]


@pytest.mark.parametrize("builder", ["unit_gnu_preprocess_argv", "builtin_probe_argv", "trusted_preprocess_argv", "system_ast_argv"])
def test_failed_gnu_mode_and_probe_runs_are_errors(needs_clang, tmp_path, monkeypatch, builder):
    monkeypatch.setattr(c_interface, builder, _failing_argv)
    result = _run(tmp_path, header=LIBRARY_PROTOTYPE_HEADER.replace("{PROTOTYPE}", INDEX_PROTOTYPE), sources={SOURCE: LOOP_SOURCE})
    assert result.outcome is Outcome.ERROR, result.summary
    assert result.details["interface"]["checked"] is False
