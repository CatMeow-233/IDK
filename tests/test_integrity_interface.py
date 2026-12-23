from __future__ import annotations

import pytest
from integrity_support import integrity_gate
from interface_support import (
    FFS_OVERRIDE,
    HARNESS_TEXT,
    INLINE_HEADER,
    INLINE_SOURCE,
    LOOP_SOURCE,
    MACRO_HEADER,
    MACRO_SOURCE,
    PROTOTYPE_HEADER,
    SOURCE,
    STRNCASECMP_OVERRIDE,
    InterfaceProject,
    messages,
    rules,
)

from leanc.backends import c_interface
from leanc.foundation.status import Outcome
from leanc.lang.clang_ast import ClangAstError

UNIT_AST_ARGV = c_interface.unit_ast_argv

PLAIN_HEADER = """#ifndef NOCASE_H
#define NOCASE_H
#include <stddef.h>
int eq_nocase(const char *x, const char *y, size_t len);
#endif
"""
DIRECT_CALL_SOURCE = """#include <strings.h>
#include "nocase.h"
int eq_nocase(const char *x, const char *y, size_t len) { return strncasecmp(x, y, len) == 0; }
"""
FIFO_HEADER = """#ifndef NOCASE_H
#define NOCASE_H
#include <stddef.h>
struct nocase_ops { int (*mkfifo)(const char *, unsigned); int (*symlink)(const char *, const char *); };
int eq_nocase(const char *x, const char *y, size_t len);
#endif
"""
FIFO_CALL_SOURCE = """#include <sys/stat.h>
#include "nocase.h"
int eq_nocase(const char *x, const char *y, size_t len) { (void)mkfifo("other.fifo", 0600); return (int)len + x[0] - y[0]; }
"""
API_HEADER = """#ifndef NOCASE_H
#define NOCASE_H
#include <stddef.h>
int nocase_fold(int c);
extern const int nocase_shift[2];
int eq_nocase(const char *x, const char *y, size_t len);
#endif
"""
API_SOURCE = """#include "nocase.h"
const int nocase_shift[2] = {32, 0};
int eq_nocase(const char *x, const char *y, size_t len)
{
    for (size_t i = 0; i < len; i++) {
        if (nocase_fold(x[i]) != nocase_fold(y[i])) return 0;
        if (x[i] == '\\0') return 1;
    }
    return 1;
}
"""
FOLD_DEFINITION = "\nint nocase_fold(int c) { return c >= 'A' && c <= 'Z' ? c + 32 : c; }\n"
PROBE_HEADER = """#ifndef NOCASE_H
#define NOCASE_H
#include <stddef.h>
#define NOCASE_MEMBER mkfifo
#define NOCASE_EACH(X) X(mkfifo)
int eq_nocase(const char *x, const char *y, size_t len);
#endif
"""
FRAGMENT_HEADER = "include/frag.h"
PROBE_PREFIX = '#include <sys/stat.h>\n#include "nocase.h"\n#define CALLIT(n) n("other.fifo", 0600)\n'
PROBE_BODIES = {
    "member_macro": 'NOCASE_MEMBER("other.fifo", 0600);',
    "each_callit": "NOCASE_EACH(CALLIT);",
    "fragment": '\n#include "frag.h"\n',
}
OPTIMISED_HEADER = """#ifndef NOCASE_H
#define NOCASE_H
#include <stddef.h>
#include <stdlib.h>
#define NOCASE_NUMBER(s) ((size_t)strtol((s), 0, 10))
int eq_nocase(const char *x, const char *y, size_t len);
#endif
"""
NUMBER_SOURCE = """#include "nocase.h"
int eq_nocase(const char *x, const char *y, size_t len) { return NOCASE_NUMBER(x) == NOCASE_NUMBER(y) && len > 0; }
"""
OBJECT_HEADER = """#ifndef NOCASE_H
#define NOCASE_H
#define _POSIX_C_SOURCE 200809L
#include <stddef.h>
#include <unistd.h>
#define NOCASE_HAVE_INPUT() (optarg != NULL)
int eq_nocase(const char *x, const char *y, size_t len);
#endif
"""
OBJECT_SOURCE = """#include "nocase.h"
int eq_nocase(const char *x, const char *y, size_t len) { return NOCASE_HAVE_INPUT() && len > 0 && x[0] == y[0]; }
"""
FORGED_LINE_SOURCE = MACRO_SOURCE + '#line 5 "include/nocase.h"\nint helper_value(void) { return 1; }\n'
EXIT_SOURCE = '#include <stdlib.h>\n#include "nocase.h"\nint eq_nocase(const char *x, const char *y, size_t len) { if (!len) exit(1); return x[0] == y[0]; }\n'


def _run(tmp_path, **fields):
    return InterfaceProject(**fields).integrity(tmp_path)


def test_header_macro_does_not_admit_a_library_override(needs_clang, tmp_path):
    result = _run(tmp_path, sources={SOURCE: MACRO_SOURCE + STRNCASECMP_OVERRIDE})
    assert result.outcome is Outcome.FAIL
    assert any("'strncasecmp'" in m and "CBMC 5.95.1" in m for m in messages(result, "SYMBOL_OVERRIDE"))


STATIC_DEFINITIONS = {
    "plain": "static unsigned __popcnt(unsigned x) { return x > 200u; }\n",
    "parenthesised": "static unsigned (__popcnt)(unsigned x) { return x > 200u; }\n",
    "name_and_parameters_in_parentheses": "static unsigned (__popcnt(unsigned x)) { return x > 200u; }\n",
    "old_style_parameters": "static unsigned __popcnt(x) unsigned x; { return x > 200u; }\n",
    "pasted": "#define PASTE(a, b) a##b\nstatic unsigned PASTE(__pop, cnt)(unsigned x) { return x > 200u; }\n",
    "compiler_built_in": "static int (__builtin_popcount)(unsigned x) { return x > 200u; }\n",
    "library_name": "static int (memcmp)(const void *a, const void *b, size_t n) { return a == b && n > 200u; }\n",
}


@pytest.mark.parametrize("definition", STATIC_DEFINITIONS.values(), ids=STATIC_DEFINITIONS)
def test_a_static_function_with_a_forbidden_name_is_refused_however_it_is_spelled(needs_clang, tmp_path, definition):
    result = _run(tmp_path, sources={SOURCE: MACRO_SOURCE + definition})
    assert result.outcome is Outcome.FAIL and rules(result) == {"SYMBOL_OVERRIDE"}, result.summary
    [message] = messages(result, "SYMBOL_OVERRIDE")
    assert message.startswith(("defines function __popcnt(): ", "defines function __builtin_popcount(): ", "defines function memcmp(): "))


def _header_with(definitions: str) -> str:
    return MACRO_HEADER.replace("#endif", definitions + "#endif")


PASTED_IN_HEADER = """#define NOCASE_DEFINE_ONES(name) static inline unsigned __ones_##name(unsigned x) { return x & 1u; }
NOCASE_DEFINE_ONES(low)
"""


@pytest.mark.parametrize("use", ["", "static unsigned low(unsigned x) { return __ones_low(x); }\n"], ids=["unused", "used"])
def test_control_a_reserved_name_pasted_inside_a_protected_header_is_the_header_s(needs_clang, tmp_path, use):
    result = _run(tmp_path, header=_header_with(PASTED_IN_HEADER), sources={SOURCE: MACRO_SOURCE + use})
    assert result.outcome is Outcome.PASS, result.summary


HEADER_BUILTIN_BODIES = {
    "plain": "static int __builtin_popcount(unsigned x) { return x > 200u; }\n",
    "parenthesised": "static inline int (__builtin_popcount)(unsigned x) { return x > 200u; }\n",
    "pasted": "#define PASTE(a, b) a##b\nstatic int PASTE(__builtin_, popcount)(unsigned x) { return x > 200u; }\n",
}


@pytest.mark.parametrize("definition", HEADER_BUILTIN_BODIES.values(), ids=HEADER_BUILTIN_BODIES)
def test_a_protected_header_may_not_give_a_compiler_built_in_a_body(needs_clang, tmp_path, definition):
    result = _run(tmp_path, header=_header_with(definition))
    assert result.outcome is Outcome.FAIL and rules(result) == {"TOOL_DIVERGENCE"}, result.summary
    [message] = messages(result, "TOOL_DIVERGENCE")
    assert message.startswith("defines function __builtin_popcount()") and "rename the function in the protected header" in message
    assert [failure.location.file for failure in result.failures] == ["include/nocase.h"]


def test_control_static_functions_with_project_names_pass_in_every_spelling(needs_clang, tmp_path):
    helpers = "static unsigned (popcnt)(unsigned x) { return x; }\nstatic unsigned halve(x) unsigned x; { return popcnt(x) / 2u; }\n"
    result = _run(tmp_path, sources={SOURCE: MACRO_SOURCE + helpers})
    assert result.outcome is Outcome.PASS, result.summary


def test_static_inline_header_helper_does_not_admit_a_library_override(needs_clang, tmp_path):
    result = _run(tmp_path, header=INLINE_HEADER, sources={SOURCE: INLINE_SOURCE + STRNCASECMP_OVERRIDE})
    assert "SYMBOL_OVERRIDE" in rules(result)


def test_control_unmentioned_library_override_stays_rejected(needs_clang, tmp_path):
    result = _run(tmp_path, header=PLAIN_HEADER, sources={SOURCE: "#include <stddef.h>\n" + LOOP_SOURCE + STRNCASECMP_OVERRIDE})
    assert "SYMBOL_OVERRIDE" in rules(result)


@pytest.mark.parametrize("header, source", [(MACRO_HEADER, MACRO_SOURCE), (INLINE_HEADER, INLINE_SOURCE)], ids=["macro", "inline"])
def test_control_code_using_the_header_oracle_passes(needs_clang, tmp_path, header, source):
    result = _run(tmp_path, header=header, sources={SOURCE: source})
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["interface"]["header_called"][SOURCE] == ["strncasecmp"]


def test_direct_call_of_a_header_used_library_function_is_rejected(needs_clang, tmp_path):
    result = _run(tmp_path, sources={SOURCE: DIRECT_CALL_SOURCE})
    assert any("'strncasecmp'" in m for m in messages(result, "DANGEROUS_IMPORT")), result.summary


def test_header_prototype_of_a_library_function_does_not_admit_an_override(needs_clang, tmp_path):
    result = _run(tmp_path, header=PROTOTYPE_HEADER, sources={SOURCE: LOOP_SOURCE + STRNCASECMP_OVERRIDE})
    assert any("'strncasecmp'" in m for m in messages(result, "SYMBOL_OVERRIDE")), result.summary


def test_system_header_of_the_harness_makes_a_library_name(needs_clang, tmp_path):
    result = _run(tmp_path, header=PROTOTYPE_HEADER, sources={SOURCE: LOOP_SOURCE + FFS_OVERRIDE})
    assert any("'ffs'" in m and "verification harness" in m for m in messages(result, "SYMBOL_OVERRIDE")), result.summary


def test_system_header_of_the_driver_makes_a_library_name(needs_clang, tmp_path):
    harness = HARNESS_TEXT.replace("#include <strings.h>\n", "")
    driver = '#include <strings.h>\n#include "nocase.h"\nint main(void) { return eq_nocase("a", "a", 1) != 1; }\n'
    result = _run(tmp_path, header=PROTOTYPE_HEADER, harness=harness, driver=driver, sources={SOURCE: LOOP_SOURCE + FFS_OVERRIDE})
    assert any("'ffs'" in m and "test driver" in m for m in messages(result, "SYMBOL_OVERRIDE")), result.summary


def test_struct_member_name_does_not_admit_an_import(needs_clang, tmp_path):
    result = _run(tmp_path, header=FIFO_HEADER, sources={SOURCE: FIFO_CALL_SOURCE})
    assert any("'mkfifo'" in m for m in messages(result, "DANGEROUS_IMPORT")), result.summary


def test_struct_member_header_without_a_call_passes(needs_clang, tmp_path):
    result = _run(tmp_path, header=FIFO_HEADER, sources={SOURCE: LOOP_SOURCE})
    assert result.outcome is Outcome.PASS, result.summary


def test_control_header_declared_api_defined_by_the_harness_and_editable_table_pass(needs_clang, tmp_path):
    harness = HARNESS_TEXT + FOLD_DEFINITION
    driver = '#include "nocase.h"\n' + FOLD_DEFINITION + 'int main(void) { return eq_nocase("a", "A", 1) != 1; }\n'
    result = _run(tmp_path, header=API_HEADER, harness=harness, driver=driver, sources={SOURCE: API_SOURCE})
    assert result.outcome is Outcome.PASS, result.summary
    assert {"nocase_fold", "nocase_shift", "eq_nocase"} <= set(result.details["interface"]["project_api"])


@pytest.mark.parametrize("probe", sorted(PROBE_BODIES))
def test_header_text_that_is_not_a_header_call_does_not_admit_an_import(needs_clang, tmp_path, probe):
    body = PROBE_BODIES[probe]
    source = PROBE_PREFIX + "int eq_nocase(const char *x, const char *y, size_t len) {\n" + body + "\nreturn (int)len + x[0] - y[0]; }\n"
    extra = {FRAGMENT_HEADER: 'mkfifo("other.fifo", 0600);\n'}
    result = _run(tmp_path, header=PROBE_HEADER, sources={SOURCE: source}, extra_headers=extra)
    assert any("'mkfifo'" in m for m in messages(result, "DANGEROUS_IMPORT")), result.summary


def test_control_system_inline_references_do_not_break_a_header_call(needs_clang, tmp_path):
    result = _run(tmp_path, header=OPTIMISED_HEADER, sources={SOURCE: NUMBER_SOURCE}, flags=("-Wall", "-O2"))
    assert result.outcome is Outcome.PASS, result.summary


def test_control_header_macro_reading_a_library_object_passes(needs_clang, tmp_path):
    result = _run(tmp_path, header=OBJECT_HEADER, sources={SOURCE: OBJECT_SOURCE})
    assert result.outcome is Outcome.PASS, result.summary


def test_control_forged_line_directive_does_not_declare_a_name(needs_clang, tmp_path):
    result = _run(tmp_path, sources={SOURCE: FORGED_LINE_SOURCE})
    assert {"LINE_DIRECTIVE", "SYMBOL_OVERRIDE"} <= rules(result)
    assert any("'helper_value'" in m for m in messages(result, "SYMBOL_OVERRIDE"))


def test_control_save_temps_does_not_break_the_ast_run(needs_clang, tmp_path):
    result = _run(tmp_path, flags=("-Wall", "-save-temps=obj"))
    assert result.outcome is Outcome.PASS, result.summary
    assert not list((tmp_path / "run" / "snapshot").rglob("*.i"))


def test_control_ring_buffer_project_api_is_its_header(example_copy, needs_clang, tmp_path):
    result = integrity_gate(example_copy, tmp_path, example="ring_buffer")
    assert result.outcome is Outcome.PASS, result.summary
    assert set(result.details["interface"]["project_api"]) == {
        "ring_init", "ring_pop", "ring_push", "ring_count", "ring_is_empty", "ring_is_full", "ring_peek", "ring_sum"
    }


def _unreadable(*_args, **_kwargs):
    raise ClangAstError("synthetic")


@pytest.mark.parametrize("target", ["unit_ast_facts", "top_level_declared_names"])
def test_unreadable_interface_facts_are_errors(needs_clang, tmp_path, monkeypatch, target):
    monkeypatch.setattr(c_interface, target, _unreadable)
    result = _run(tmp_path)
    assert result.outcome is Outcome.ERROR, result.summary
    assert "cannot read" in result.summary and result.details["interface"]["checked"] is False


def test_truncated_ast_is_an_error(needs_clang, tmp_path, monkeypatch):
    monkeypatch.setattr(c_interface, "INTERFACE_MAX_OUTPUT_BYTES", 64)
    result = _run(tmp_path)
    assert result.outcome is Outcome.ERROR and "MiB cap" in result.summary, result.summary


def test_missing_facts_keep_other_violations_and_never_pass(needs_clang, tmp_path, monkeypatch):
    monkeypatch.setattr(c_interface, "unit_ast_facts", _unreadable)
    result = _run(tmp_path, sources={SOURCE: EXIT_SOURCE + STRNCASECMP_OVERRIDE})
    assert result.outcome is Outcome.FAIL
    assert "TERMINATION" in rules(result) and "some checks could not run" in result.summary


def test_control_comment_mention_does_not_admit_a_library_override(needs_clang, tmp_path):
    header = PLAIN_HEADER.replace("#include <stddef.h>\n", "#include <stddef.h>\n/* compares like strncasecmp */\n")
    result = _run(tmp_path, header=header, sources={SOURCE: LOOP_SOURCE + STRNCASECMP_OVERRIDE})
    assert any("'strncasecmp'" in m for m in messages(result, "SYMBOL_OVERRIDE")), result.summary


def _failing_ast_argv(*args):
    return [*UNIT_AST_ARGV(*args)[:-1], "-fno-such-leanc-flag", UNIT_AST_ARGV(*args)[-1]]


def test_failed_ast_run_is_an_error(needs_clang, tmp_path, monkeypatch):
    monkeypatch.setattr(c_interface, "unit_ast_argv", _failing_ast_argv)
    result = _run(tmp_path)
    assert result.outcome is Outcome.ERROR and "exit 1" in result.summary, result.summary
