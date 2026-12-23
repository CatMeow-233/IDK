from __future__ import annotations

from pathlib import Path

import pytest

from leanc.rules.cpp_rules import check_cpp_object_symbols, header_facts
from leanc.rules.source import source_violations
from leanc.specs.loader import load_spec

SPEC = load_spec(Path(__file__).resolve().parent.parent / "examples/cpp_ring_buffer/spec.yaml")
SOURCE = SPEC.sources.editable[0]
TARGET = SPEC.target.function
HEADER = """extern "C" int area();
extern "C" int fork();
namespace lc { int get(); int nondet_size(); int _Hidden(); }
struct Pool { void* operator new(unsigned long size); };
#define LIMIT 4
"""
HEADERS = {"include/api.hpp": HEADER}


@pytest.mark.parametrize(
    "text, message",
    [
        (f"#define {TARGET}(x) 0\n", "redefining the target function"),
        ("#undef LIMIT\n", "redefining a macro of the protected interface"),
        ("#define assert(x) 0\n", "redefining a C library name"),
        ("namespace { int _Hidden() { return 0; } }\n", "_Hidden(): reserved / harness-only name"),
        ("void* operator new(unsigned long size) { return nullptr; }\n", "defines the global operator new"),
        ("int v = __GNUC__;\n", "'__GNUC__' has a different value"),
    ],
)
def test_source_refusal(text, message):
    found = source_violations(SPEC, SOURCE, text, headers=HEADERS)
    assert len(found) == 1 and message in found[0].message


@pytest.mark.parametrize(
    "name, nm_type, demangled, rule",
    [
        ("nondet_int", "U", "nondet_int", "CPROVER_BUILTIN"),
        ("fork", "U", "fork", "DANGEROUS_IMPORT"),
        ("area", "w", "area", "DANGEROUS_IMPORT"),
        ("mkfifo", "U", "mkfifo", "DANGEROUS_IMPORT"),
        ("__dso_handle", "U", "__dso_handle", "TERMINATION"),
        ("_ZN2lc3get", "U", "<", "DANGEROUS_IMPORT"),
        ("_ZN2lc3get", "T", "<", "SYMBOL_OVERRIDE"),
        ("_ZN2lc11nondet_sizeEv", "T", "lc::nondet_size()", "SYMBOL_OVERRIDE"),
        ("_ZN2lc7_HiddenEv", "T", "lc::_Hidden()", "SYMBOL_OVERRIDE"),
        ("_Znwm", "T", "operator new(unsigned long)", "SYMBOL_OVERRIDE"),
        ("area", "W", "area", "SYMBOL_OVERRIDE"),
        ("area", "i", "area", "SYMBOL_OVERRIDE"),
        ("fork", "T", "fork", "SYMBOL_OVERRIDE"),
        ("helper", "T", "helper", "SYMBOL_OVERRIDE"),
    ],
)
def test_object_refusal(name, nm_type, demangled, rule):
    facts = header_facts(HEADERS)
    found = check_cpp_object_symbols(SPEC, SOURCE, [(name, nm_type, demangled)], facts=facts, defined_elsewhere=set())
    assert [violation.rule for violation in found] == [rule]


def test_a_name_the_header_declares_is_admitted():
    symbols = [("area", "T", "area"), ("_ZN2lc3getEv", "U", "lc::get()"), ("_ZN4PoolnwEm", "T", "Pool::operator new(unsigned long)")]
    assert check_cpp_object_symbols(SPEC, SOURCE, symbols, facts=header_facts(HEADERS), defined_elsewhere=set()) == []
