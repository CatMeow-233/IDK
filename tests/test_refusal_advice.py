from __future__ import annotations

import pytest
from integrity_support import DEFAULT_FLAGS, EXAMPLES, by_rule, compiled_integrity, integrity_gate, shipped
from interface_support import HARNESS_TEXT, LOOP_SOURCE, MACRO_HEADER, SOURCE, InterfaceProject, messages

from leanc.backends.cbmc import run_cbmc
from leanc.foundation.models import FailureReport, Location
from leanc.foundation.status import Outcome
from leanc.lang.c_lexer import CSource
from leanc.pipeline.repair_progress import compare_key
from leanc.rules.c_names import (
    ALLOWED_IMPORTS,
    CTYPE_TABLE_FUNCTIONS,
    LIBRARY_FUNCTIONS_WITH_CBMC_MODEL,
    LIBRARY_FUNCTIONS_WITHOUT_CBMC_MODEL,
)
from leanc.rules.c_symbols import LibraryReason, SymbolInterface, check_object_symbols
from leanc.rules.cbmc_library_models import CBMC_LIBRARY_MODELS
from leanc.rules.iso_c_library import ISO_C_LIBRARY_NAMES
from leanc.rules.library_models import OWN_MODELS
from leanc.rules.preprocessor import FEATURE_TEST_MACROS
from leanc.specs.loader import load_spec
from leanc.toolchain.context import VerifyOptions, make_context

REFUSED = "DANGEROUS_IMPORT"
CTYPE_TABLE = "__ctype_b_loc"
HARNESS_BODY = "in the verification harness"
WITHOUT_MODEL, WITH_MODEL = "qsort", "tolower"
LIBRARY = {name: LibraryReason.C_LIBRARY.value for name in (WITHOUT_MODEL, WITH_MODEL)}
DECLARED = SymbolInterface(frozenset(), LIBRARY, frozenset(), frozenset(LIBRARY))
UNDECLARED = SymbolInterface(frozenset(), LIBRARY, frozenset())
DIGIT_CALL = "isdigit((unsigned char)x[0])"
DIGIT_TEST = "(x[0] >= '0' && x[0] <= '9')"
DIGIT_SOURCE = "#include <ctype.h>\n" + LOOP_SOURCE.replace("size_t i = 0; i < len", "size_t i = 0 * (size_t){test}; i < len")
SPAN_HEADER = MACRO_HEADER.replace("#include <strings.h>\n", "#include <string.h>\n#include <strings.h>\n").replace(
    "int eq_nocase", "static inline size_t nocase_span(const char *s) { return strspn(s, \"\"); }\nint eq_nocase"
)
SPAN_SOURCE = LOOP_SOURCE.replace("size_t i = 0;", "size_t i = nocase_span(x);")
SPAN_BODY = """size_t strspn(const char *s, const char *accept)
{
    size_t n = 0;
    while (s[n] != '\\0' && strchr(accept, s[n]) != NULL) n++;
    return n;
}
"""
RUN_TIME_SIZED_PARAMETER = "static int first(size_t n, size_t k, const int a[n][k]) { return a[0][0]; }\n"
FLAT_PARAMETER = "static int first(size_t n, size_t k, const int *a) { return n * k > 0 ? a[0] : 0; }\n"
USE_OF_FIRST = "    *out = first(1, 1, {argument});"


def _refusal(name: str, interface: SymbolInterface, text: str | None = None):
    source = None if text is None else CSource(text)
    spec = load_spec(EXAMPLES / "safe_array_get" / "spec.yaml")
    (found,) = check_object_symbols(spec, SOURCE, [(name, "U")], interface=interface, defined_elsewhere=set(), src=source)
    assert found.rule == REFUSED
    return found


def test_the_allowlist_is_split_by_whether_cbmc_has_a_body():
    assert LIBRARY_FUNCTIONS_WITH_CBMC_MODEL <= CBMC_LIBRARY_MODELS | OWN_MODELS
    assert LIBRARY_FUNCTIONS_WITHOUT_CBMC_MODEL.isdisjoint(CBMC_LIBRARY_MODELS | OWN_MODELS)
    functions = LIBRARY_FUNCTIONS_WITH_CBMC_MODEL | LIBRARY_FUNCTIONS_WITHOUT_CBMC_MODEL
    assert {name for name in ALLOWED_IMPORTS - functions if not name.startswith("_")} == {"stdout", "stderr"}


@pytest.mark.parametrize("interface", [DECLARED, UNDECLARED])
def test_the_way_out_names_a_harness_body_only_for_a_function_without_a_cbmc_model(interface):
    without_model, with_model = (_refusal(name, interface).message for name in (WITHOUT_MODEL, WITH_MODEL))
    for message in (without_model, with_model):
        assert "only from a protected header's own macro or static inline helper" in message
        assert "leanc spec approve" in message and "faithfully" not in message
    assert f"define '{WITHOUT_MODEL}' {HARNESS_BODY}" in without_model
    assert "part of the approved specification" in without_model and HARNESS_BODY not in with_model


def test_an_undeclared_project_function_is_not_sent_to_the_harness():
    message = _refusal("helper", UNDECLARED).message
    assert "declare the project function in a protected header" in message and HARNESS_BODY not in message


def test_a_ctype_refusal_names_the_macros_and_the_line_of_the_first():
    text = "int f(int c)\n{\n    return isspace(c) || isdigit(c);\n}\n"
    found = _refusal(CTYPE_TABLE, UNDECLARED, text)
    assert "This file uses isdigit, isspace." in found.message and found.line == 3
    assert "range test" in found.message and "allowed:" not in found.message
    through_header = _refusal(CTYPE_TABLE, UNDECLARED, "int f(int c) { return helper(c); }\n")
    assert "through a protected header" in through_header.message and through_header.line is None
    assert {name for names in CTYPE_TABLE_FUNCTIONS.values() for name in names} <= ISO_C_LIBRARY_NAMES


def test_a_definition_of_the_ctype_table_function_is_refused_as_a_definition():
    spec = load_spec(EXAMPLES / "safe_array_get" / "spec.yaml")
    (found,) = check_object_symbols(spec, SOURCE, [(CTYPE_TABLE, "T")], interface=UNDECLARED, defined_elsewhere=set())
    assert found.rule == "SYMBOL_OVERRIDE" and "range test" not in found.message


def test_a_ctype_refusal_keeps_its_identity_when_the_calls_move():
    def key(text: str) -> str:
        found = _refusal(CTYPE_TABLE, UNDECLARED, text)
        location = Location(file=found.file, line=found.line)
        return compare_key(FailureReport(id="i", kind="policy", tool="leanc-integrity", property_id=found.rule, description=found.message, location=location))

    assert key("int f(int c) { return isdigit(c); }\n") == key("\n\nint f(int c) { return isspace(c) + isdigit(c); }\n")


def test_a_range_test_is_the_way_out_and_a_header_wrapper_of_the_macro_is_not(needs_clang, tmp_path):
    direct = InterfaceProject(sources={SOURCE: DIGIT_SOURCE.replace("{test}", DIGIT_CALL)})
    wrapper = "static inline int nocase_digit(const char *x) { return " + DIGIT_CALL + "; }\nint eq_nocase"
    header = MACRO_HEADER.replace("#include <stddef.h>\n", "#include <ctype.h>\n#include <stddef.h>\n").replace("int eq_nocase", wrapper)
    through_header = {SOURCE: DIGIT_SOURCE.replace("{test}", "nocase_digit(x)")}
    wrapped = InterfaceProject(header=header, sources=through_header)
    function = InterfaceProject(header=header.replace("<ctype.h>\n", "<ctype.h>\n#undef isdigit\n"), sources=through_header)
    explicit = InterfaceProject(sources={SOURCE: DIGIT_SOURCE.replace("{test}", DIGIT_TEST)})
    for name, project in (("direct", direct), ("wrapped", wrapped)):
        result = project.integrity(tmp_path / name)
        (message,) = messages(result, REFUSED)
        assert CTYPE_TABLE in message and ("This file uses isdigit" in message) is (name == "direct"), message
        assert "header that uses the macro imports the same table" in message and "range test" in message
    for name, project in (("explicit", explicit), ("function", function)):
        passed = project.integrity(tmp_path / name)
        assert passed.outcome is Outcome.PASS, passed.summary


def test_a_header_wrapper_with_a_harness_body_is_the_way_out_for_an_unmodelled_function(needs_layout_tools, needs_clang, tmp_path):
    harness = HARNESS_TEXT.replace("#include <strings.h>\n", "#include <string.h>\n#include <strings.h>\n")
    outcomes = {}
    for name, body in (("without", ""), ("with", SPAN_BODY)):
        root = tmp_path / name
        spec = load_spec(InterfaceProject(header=SPAN_HEADER, sources={SOURCE: SPAN_SOURCE}, harness=harness + body).write(root))
        ctx = make_context(spec, root, tmp_path / f"run-{name}", VerifyOptions())
        assert compiled_integrity(ctx).outcome is Outcome.PASS
        outcomes[name] = run_cbmc(ctx).outcome
    assert outcomes == {"without": Outcome.INCONCLUSIVE, "with": Outcome.PASS}


def test_a_feature_test_macro_is_sent_to_compile_defines(needs_clang, example_copy, tmp_path):
    refused = integrity_gate(example_copy, tmp_path / "source", "#define _GNU_SOURCE\n" + shipped())
    (found,) = by_rule(refused, "TOOL_DIVERGENCE")
    assert "_GNU_SOURCE" in FEATURE_TEST_MACROS and "compile.defines" in found.message and "new approval" in found.message


def test_compile_defines_admits_the_feature_test_macro(needs_clang, example_copy, tmp_path):
    accepted = integrity_gate(example_copy, tmp_path, None, {DEFAULT_FLAGS: f"{DEFAULT_FLAGS}\n  defines: [_GNU_SOURCE]"})
    assert accepted.outcome is Outcome.PASS, accepted.summary


@pytest.mark.parametrize(
    "directives", ["#ifdef __clang__\n#endif\n#define __clang_major__ 1\n", "#ifdef _GNU_SOURCE\n#endif\n#undef _GNU_SOURCE\n"]
)
def test_only_the_definition_of_a_feature_test_macro_gets_the_compile_defines_advice(needs_clang, example_copy, tmp_path, directives):
    refused = messages(integrity_gate(example_copy, tmp_path, directives + shipped()), "TOOL_DIVERGENCE")
    assert len(refused) == 2 and "compile.defines" not in " ".join(refused)


@pytest.mark.parametrize(
    "helper,argument,refused",
    [(RUN_TIME_SIZED_PARAMETER, "(const int(*)[1])&arr[idx]", True), (FLAT_PARAMETER, "&arr[idx]", False)],
)
def test_a_flat_pointer_is_the_way_out_for_a_run_time_sized_parameter(needs_clang, example_copy, tmp_path, helper, argument, refused):
    source = shipped().replace("\nint safe_array_get(", f"\n{helper}\nint safe_array_get(", 1)
    source = source.replace("    *out = arr[idx];", USE_OF_FIRST.format(argument=argument))
    result = integrity_gate(example_copy, tmp_path, source)
    assert (result.outcome is Outcome.FAIL) is refused, result.summary
    assert all("flat pointer" in message for message in messages(result, "UNBOUNDED_STACK"))
    assert bool(messages(result, "UNBOUNDED_STACK")) is refused
