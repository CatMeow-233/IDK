from __future__ import annotations

import pytest
from integrity_support import DEFAULT_FLAGS, EXAMPLES, by_rule, compiled_integrity, integrity_gate, shipped
from interface_support import HARNESS_TEXT, LOOP_SOURCE, MACRO_HEADER, SOURCE, InterfaceProject, messages

from leanc.backends.cbmc import run_cbmc
from leanc.foundation.status import Outcome
from leanc.rules.c_names import (
    ALLOWED_IMPORTS,
    LIBRARY_FUNCTIONS_WITH_CBMC_MODEL,
    LIBRARY_FUNCTIONS_WITHOUT_CBMC_MODEL,
)
from leanc.rules.c_symbols import LibraryReason, SymbolInterface, check_object_symbols
from leanc.rules.cbmc_library_models import CBMC_LIBRARY_MODELS
from leanc.rules.library_models import OWN_MODELS
from leanc.rules.preprocessor import FEATURE_TEST_MACROS
from leanc.specs.loader import load_spec
from leanc.toolchain.context import VerifyOptions, make_context

REFUSED = "DANGEROUS_IMPORT"
HARNESS_BODY = "in the verification harness"
WITHOUT_MODEL, WITH_MODEL = "qsort", "getenv"
LIBRARY = {name: LibraryReason.C_LIBRARY.value for name in (WITHOUT_MODEL, WITH_MODEL)}
DECLARED = SymbolInterface(frozenset(), LIBRARY, frozenset(), frozenset(LIBRARY))
UNDECLARED = SymbolInterface(frozenset(), LIBRARY, frozenset())
DIGIT_CALL = "isdigit((unsigned char)x[0])"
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


def _refusal(name: str, interface: SymbolInterface):
    spec = load_spec(EXAMPLES / "safe_array_get" / "spec.yaml")
    (found,) = check_object_symbols(spec, SOURCE, [(name, "U")], interface=interface, defined_elsewhere=set())
    assert found.rule == REFUSED
    return found


def test_the_allowlist_is_split_by_whether_cbmc_gets_a_body():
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


def test_a_definition_of_the_character_table_is_refused():
    spec = load_spec(EXAMPLES / "safe_array_get" / "spec.yaml")
    (found,) = check_object_symbols(spec, SOURCE, [("__ctype_b_loc", "T")], interface=UNDECLARED, defined_elsewhere=set())
    assert found.rule == "SYMBOL_OVERRIDE"


@pytest.mark.parametrize("flag", ["-O0", "-O2"])
def test_the_macros_and_the_functions_of_ctype_are_admitted_in_editable_code_and_in_a_header(needs_clang, tmp_path, flag):
    wrapper = "static inline int nocase_digit(const char *x) { return " + DIGIT_CALL + "; }\nint eq_nocase"
    header = MACRO_HEADER.replace("#include <stddef.h>\n", "#include <ctype.h>\n#include <stddef.h>\n").replace("int eq_nocase", wrapper)
    projects = {
        "macro": InterfaceProject(sources={SOURCE: DIGIT_SOURCE.replace("{test}", DIGIT_CALL)}, flags=(flag,)),
        "function": InterfaceProject(sources={SOURCE: DIGIT_SOURCE.replace("{test}", "(tolower)(x[0] & 1)")}, flags=(flag,)),
        "header": InterfaceProject(header=header, sources={SOURCE: DIGIT_SOURCE.replace("{test}", "nocase_digit(x)")}, flags=(flag,)),
    }
    for name, project in projects.items():
        result = project.integrity(tmp_path / name)
        assert result.outcome is Outcome.PASS, result.summary


def test_a_macro_of_ctype_that_asks_the_optimiser_names_the_call_of_the_function(needs_clang, tmp_path):
    refused = InterfaceProject(sources={SOURCE: DIGIT_SOURCE.replace("{test}", "tolower(x[0] & 1)")}, flags=("-O2",)).integrity(tmp_path)
    (message,) = set(messages(refused, "TOOL_DIVERGENCE"))
    assert "__builtin_constant_p" in message and "(tolower)(c)" in message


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
