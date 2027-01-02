from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest
from cbmc_model_text_support import call_tokens
from interface_support import HARNESS_TEXT, LOOP_SOURCE, MACRO_HEADER, SOURCE, InterfaceProject

from leanc.backends.cbmc import harness_definitions, run_cbmc
from leanc.backends.cbmc.harness_definitions import HARNESS_DEFINITION_RULE_ID, shadowed_harness_definitions
from leanc.backends.cbmc.symbol_table import parse_symbol_table
from leanc.foundation.status import Outcome
from leanc.lang.clang_ast import FUNCTION_DECL, VAR_DECL, CodeOrigin, Reference, UnitAstFacts
from leanc.rules.c_symbols import (
    LibraryReason,
    SymbolInterface,
    check_object_symbols,
    header_called,
    protected_interface,
)
from leanc.lang.c_identifiers import RESERVED_IDENTIFIER_RE
from leanc.rules.c_names import LIBC_NAMES
from leanc.rules.cbmc_library_models import (
    CBMC_LIBRARY_MODELS,
    CBMC_LIBRARY_MODELS_VERSION,
    CBMC_MODEL_INTERNAL_HELPERS,
    library_model_names,
)
from leanc.rules.iso_c_library import ISO_C_LIBRARY_NAMES
from leanc.specs.loader import load_spec
from leanc.toolchain.context import VerifyOptions, make_context
from leanc.toolchain.tools import find_cbmc, find_tool, tool_version

REPO = Path(__file__).resolve().parent.parent
SPEC = REPO / "examples" / "safe_array_get" / "spec.yaml"
TARGET = "safe_array_get"
HEADER_CALL = Reference(CodeOrigin.PROTECTED_HEADER, FUNCTION_DECL, True)
HEADER_ALIAS = Reference(CodeOrigin.PROTECTED_HEADER, FUNCTION_DECL, False)
HEADER_OBJECT = Reference(CodeOrigin.PROTECTED_HEADER, VAR_DECL, False)
EDITABLE_USE = Reference(CodeOrigin.OTHER, FUNCTION_DECL, False)
SYSTEM_USE = Reference(CodeOrigin.SYSTEM, FUNCTION_DECL, False)
MODEL_TEXT_NON_FUNCTION_TOKENS = frozenset(
    {
        "defined", "else", "endif", "for", "if", "return", "sizeof", "switch", "while", "unsigned", "void",
        "va_start", "va_arg", "va_end", "fpclassify", "lpStartAddress", "start_address", "start_routine",
        "sop0", "sop1", "sop2",
    }
)
INTERFACE = SymbolInterface(
    project_api=frozenset({TARGET, "api_helper"}),
    library={"strncasecmp": LibraryReason.CBMC_MODEL.value, "ffs": LibraryReason.HARNESS_SYSTEM_HEADER.value},
    header_called=frozenset({"strncasecmp"}),
)


@pytest.fixture
def spec():
    return load_spec(SPEC)


def unit_interface_of(interface):
    return SymbolInterface(interface.project_api, interface.library, frozenset(), interface.header_declared)


def _messages(spec, symbols, interface=INTERFACE, elsewhere=frozenset()):
    return {
        violation.message.split("'")[1] if "'" in violation.message else violation.message: (violation.rule, violation.message)
        for violation in check_object_symbols(spec, "src/x.c", symbols, interface=interface, defined_elsewhere=set(elsewhere))
    }


def test_definition_rules(spec):
    found = _messages(spec, [(TARGET, "T"), ("api_helper", "T"), ("strncasecmp", "T"), ("ffs", "T"), ("helper", "T")])
    assert set(found) == {"strncasecmp", "ffs", "helper"}
    assert "CBMC 5.95.1" in found["strncasecmp"][1] and "verification harness" in found["ffs"][1]
    assert "make it static" in found["helper"][1] and "declare it in a protected header" in found["helper"][1]
    assert {rule for rule, _ in found.values()} == {"SYMBOL_OVERRIDE"}


@pytest.mark.parametrize("nm_type, kind", [("W", "weak definition"), ("V", "weak definition"), ("C", "common definition"), ("i", "indirect function")])
def test_the_target_needs_one_strong_direct_definition(spec, nm_type, kind):
    rule, message = _messages(spec, [(TARGET, nm_type)])[TARGET]
    assert rule == "SYMBOL_OVERRIDE" and message.startswith(kind)


@pytest.mark.parametrize("reason", [LibraryReason.CBMC_MODEL.value, LibraryReason.GLIBC.value, LibraryReason.HARNESS_SYSTEM_HEADER.value])
def test_target_may_not_carry_a_library_name(spec, reason):
    library_target = SymbolInterface(frozenset({TARGET}), {TARGET: reason}, frozenset(), frozenset({TARGET}))
    rule, message = _messages(spec, [(TARGET, "T")], library_target)[TARGET]
    assert rule == "SYMBOL_OVERRIDE" and f"defines the target '{TARGET}', which is a library name ({reason})" in message
    assert "rename the target in the spec, the protected header, the harness and the test driver" in message
    assert "leanc spec approve" in message and "cannot fix it" in message and "static" not in message


def test_target_with_a_non_library_name_is_admitted(spec):
    plain_target = SymbolInterface(frozenset({TARGET}), {"pow": LibraryReason.CBMC_MODEL.value}, frozenset(), frozenset({TARGET}))
    assert _messages(spec, [(TARGET, "T")], plain_target) == {}


def test_target_without_interface_facts_keeps_only_the_fact_free_rules(spec):
    assert _messages(spec, [(TARGET, "T")], interface=None) == {}


def test_import_rules(spec):
    found = _messages(spec, [("strncasecmp", "U"), ("api_helper", "U"), ("memcpy", "U"), ("other", "U"), ("mkfifo", "U")], elsewhere={"other"})
    assert set(found) == {"mkfifo"} and found["mkfifo"][0] == "DANGEROUS_IMPORT" and "allowlist" in found["mkfifo"][1]


def test_missing_interface_decides_only_what_needs_no_facts(spec):
    found = _messages(spec, [("helper", "T"), ("mkfifo", "U"), ("fork", "U"), ("exit", "U"), ("main", "T")], interface=None)
    assert set(found) == {"fork", "exit", "main"} and "'main' belongs to the trusted harness" in found["main"][1]


@pytest.mark.parametrize(
    "references, called",
    [
        ((HEADER_CALL,), True),
        ((HEADER_CALL, SYSTEM_USE), True),
        ((HEADER_OBJECT,), True),
        ((HEADER_ALIAS,), False),
        ((HEADER_CALL, EDITABLE_USE), False),
        ((SYSTEM_USE,), False),
    ],
)
def test_header_called(references, called):
    facts = UnitAstFacts(frozenset(), {}, frozenset(), {"name": references})
    assert ("name" in header_called(facts)) is called


@pytest.mark.parametrize("kind", [VAR_DECL, FUNCTION_DECL])
def test_header_use_of_a_name_editable_text_declares(kind):
    reference = Reference(CodeOrigin.PROTECTED_HEADER, kind, kind == FUNCTION_DECL)
    facts = UnitAstFacts(frozenset(), {}, frozenset(), {"mkfifo": (reference,)}, frozenset({"mkfifo"}))
    assert ("mkfifo" in header_called(facts)) is (kind == FUNCTION_DECL)


def test_protected_interface_removes_library_names():
    unit = UnitAstFacts(frozenset({"api", "strncasecmp", "ffs", "index", "strspn"}), {"index": "/usr/include/strings.h"}, frozenset({"strspn"}), {})
    interface = protected_interface({"src/a.c": unit}, frozenset({"ffs"}), frozenset())
    assert interface.project_api == {"api"}
    assert interface.library["index"].startswith("a system header, or a file entered through /proc or /dev, that src/a.c includes")
    assert "strspn" in interface.library and "ffs" in interface.library


def test_cbmc_model_internal_helpers_are_library_names(spec):
    interface = protected_interface({"src/x.c": UnitAstFacts(frozenset(CBMC_MODEL_INTERNAL_HELPERS), {}, frozenset(), {})}, frozenset(), frozenset())
    assert interface.project_api == frozenset()
    assert {interface.library[name] for name in CBMC_MODEL_INTERNAL_HELPERS} == {LibraryReason.CBMC_MODEL_HELPER.value}
    found = _messages(spec, [(name, "D") for name in sorted(CBMC_MODEL_INTERNAL_HELPERS)], unit_interface_of(interface))
    assert set(found) == CBMC_MODEL_INTERNAL_HELPERS and {rule for rule, _ in found.values()} == {"SYMBOL_OVERRIDE"}
    assert all(LibraryReason.CBMC_MODEL_HELPER.value in message for _, message in found.values())


def test_cbmc_library_model_pin_contents():
    assert len(CBMC_LIBRARY_MODELS) == 486
    assert {"strncasecmp", "memcpy", "strdup", "getenv"} <= CBMC_LIBRARY_MODELS
    assert {"mkfifo", "symlink", "ffs", "strspn"}.isdisjoint(CBMC_LIBRARY_MODELS)


def test_cbmc_library_model_pin_matches_the_installed_cbmc(needs_cbmc):
    cbmc = find_cbmc()
    version = tool_version(cbmc) or ""
    assert f"(cbmc-{CBMC_LIBRARY_MODELS_VERSION})" in version, (
        f"installed cbmc is {version!r}: re-pin CBMC_LIBRARY_MODELS and CBMC_LIBRARY_MODELS_VERSION in "
        "leanc/rules/cbmc_library_models.py from library_model_names() of that binary"
    )
    assert library_model_names(Path(os.path.realpath(cbmc)).read_bytes()) == CBMC_LIBRARY_MODELS


def test_cbmc_library_models_call_only_models_reserved_names_or_known_non_functions(needs_cbmc):
    cbmc = find_cbmc()
    version = tool_version(cbmc) or ""
    assert f"(cbmc-{CBMC_LIBRARY_MODELS_VERSION})" in version, f"installed cbmc is {version!r}: re-check the model call tokens"
    tokens = call_tokens(Path(os.path.realpath(cbmc)).read_bytes())
    unexpected = {
        token for token in tokens - CBMC_LIBRARY_MODELS - MODEL_TEXT_NON_FUNCTION_TOKENS
        if not RESERVED_IDENTIFIER_RE.match(token)
    }
    assert unexpected == CBMC_MODEL_INTERNAL_HELPERS, (
        f"CBMC's library models define or call non-model names other than CBMC_MODEL_INTERNAL_HELPERS: {sorted(unexpected)}"
    )
    assert {"pow", "fabs", "fegetround", "exp2", "copysign"} <= tokens


def _symbol_table(cbmc: str, directory: Path, name: str, text: str):
    (directory / name).write_text(text)
    proc = subprocess.run([cbmc, name, "--show-symbol-table", "--json-ui"], cwd=directory, capture_output=True, text=True, check=True)
    table = parse_symbol_table(proc.stdout)
    assert not isinstance(table, str), table
    return table


def test_editable_definition_of_a_harness_definition_is_found(needs_cbmc, tmp_path):
    cbmc = find_cbmc()
    shared = "include/api.h"
    (tmp_path / "include").mkdir()
    (tmp_path / shared).write_text("static inline int twice(int x) { return 2 * x; }\nint same_place;\n")
    harness = _symbol_table(cbmc, tmp_path, "h.c", '#include "include/api.h"\nint oracle(int x) { return x; }\nconst int tab[2] = {1, 2};\nint main(void) { return oracle(tab[0]); }\n')
    editable = _symbol_table(cbmc, tmp_path, "e.c", '#include "include/api.h"\nint oracle(int x) { return x + 1; }\nconst int tab[2] = {3, 4};\nstatic int local(void) { return 0; }\nint f(void) { return local(); }\n')
    shadowed = shadowed_harness_definitions(harness, editable)
    assert [item.split(" ")[0] for item in shadowed] == ["oracle", "tab"]


def test_cbmc_gate_rejects_an_editable_copy_of_a_harness_definition(needs_cbmc, needs_clang, tmp_path):
    oracle = "int nocase_ref(const char *x, const char *y, size_t len) { return strncasecmp(x, y, len) == 0; }\n"
    header = MACRO_HEADER.replace("int eq_nocase", "int nocase_ref(const char *x, const char *y, size_t len);\nint eq_nocase")
    harness = HARNESS_TEXT.replace("(strncasecmp(x, y, 1) == 0)", "nocase_ref(x, y, 1)") + oracle
    for name, extra in (("honest", ""), ("shadow", "int nocase_ref(const char *x, const char *y, size_t len) { return eq_nocase(x, y, len); }\n")):
        project = InterfaceProject(header=header, harness=harness, sources={SOURCE: LOOP_SOURCE + extra})
        root = tmp_path / name
        ctx = make_context(load_spec(project.write(root)), root, tmp_path / f"run-{name}", VerifyOptions())
        result = run_cbmc(ctx)
        if name == "honest":
            assert result.outcome is Outcome.PASS, result.summary
        else:
            assert result.outcome is Outcome.ERROR and "nocase_ref" in result.summary, result.summary
            assert {d.rule_id for d in result.diagnostics} == {HARNESS_DEFINITION_RULE_ID}


ISO_C17_HEADERS = (
    "assert complex ctype errno fenv float inttypes iso646 limits locale math setjmp signal stdalign stdarg stdatomic "
    "stdbool stddef stdint stdio stdlib stdnoreturn string tgmath threads time uchar wchar wctype"
).split()
RESERVED_PREFIX = "_"


def test_iso_c_list_covers_the_strict_c17_headers(needs_clang, tmp_path):
    (tmp_path / "all.c").write_text("".join(f"#include <{header}.h>\n" for header in ISO_C17_HEADERS))
    proc = subprocess.run([find_tool("clang"), "-std=c17", "-fsyntax-only", "-Xclang", "-ast-dump=json", "all.c"],
                          cwd=tmp_path, capture_output=True, text=True, check=True)
    declared = {node["name"] for node in json.loads(proc.stdout)["inner"]
                if node.get("kind") in (FUNCTION_DECL, VAR_DECL) and node.get("name") and not node.get("isImplicit")}
    public = {name for name in declared if not name.startswith(RESERVED_PREFIX)}
    assert public - ISO_C_LIBRARY_NAMES - LIBC_NAMES - CBMC_LIBRARY_MODELS == set()
    assert {"strspn", "strcspn", "remove", "rename", "atof", "hypot", "fma", "thrd_create"} <= ISO_C_LIBRARY_NAMES


def test_iso_c_names_are_library_names_without_any_unit_fact():
    interface = protected_interface({"src/a.c": UnitAstFacts(frozenset({"strspn", "api"}), {}, frozenset(), {})}, frozenset(), frozenset())
    assert interface.project_api == {"api"}
    assert interface.library["strspn"] == LibraryReason.ISO_C.value


def test_header_declared_library_import_has_its_own_message():
    interface = SymbolInterface(frozenset(), {"strncasecmp": LibraryReason.CBMC_MODEL.value}, frozenset(), frozenset({"strncasecmp"}))
    spec = load_spec(SPEC)
    found = check_object_symbols(spec, "src/a.c", [("strncasecmp", "U")], interface=interface, defined_elsewhere=set())
    assert [v.rule for v in found] == ["DANGEROUS_IMPORT"]
    message = found[0].message
    assert "a protected header declares it, but it is a library name" in message
    helper = message.index("call the library function only from a protected header's own macro or static inline helper")
    rename = message.index("if the name is meant to be a project function, rename it in the protected header")
    assert helper < rename and "rename the project function" not in message


def test_harness_symbol_table_failures_are_errors(needs_cbmc, needs_clang, tmp_path, monkeypatch):
    project = InterfaceProject(sources={SOURCE: LOOP_SOURCE})
    for name, patch in (("exit", ("SHOW_SYMBOL_TABLE", ("--no-such-option",))), ("unparsable", ("parse_symbol_table", lambda _text: "unparsable"))):
        with monkeypatch.context() as patched:
            patched.setattr(harness_definitions, *patch)
            root = tmp_path / name
            ctx = make_context(load_spec(project.write(root)), root, tmp_path / f"run-{name}", VerifyOptions())
            result = run_cbmc(ctx)
        assert result.outcome is Outcome.ERROR and "symbol-table" in result.summary.replace(" ", "-"), result.summary
        assert len(list((ctx.run_dir / "logs").glob("*symbol_table_harness.stdout.txt"))) == 1
