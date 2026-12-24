from __future__ import annotations

import json
from typing import Any

import pytest

from leanc.backends.inductive.harness_calls import ReturnKind
from leanc.backends.cbmc.symbol_table import SymbolTable, parse_symbol_table
from leanc.backends.inductive.symbols import (
    CBMC_BUILTIN_DEFINITIONS,
    RENAME_REMEDY,
    capture_problems,
    claimed_problems,
    redefined_trusted,
    return_kinds,
    trusted_definitions,
    unit_definitions,
    unlocated_definitions,
)

HARNESS = "harness/inductive.c"
EDITABLE = "src/tally.c"
HARNESS_MODULE = "trusted_1_harness"
EDITABLE_MODULE = "editable_00"


def symbol(
    module: str,
    file: str | None,
    line: str = "1",
    *,
    base: str | None = None,
    value: str = "compiled",
    local: bool = False,
    static: bool = False,
    extern: bool = False,
    is_type: bool = False,
    type_id: str = "code",
    returns: str | None = "signedbv",
) -> dict[str, Any]:
    location = {"id": "", "namedSub": {"file": {"id": file}, "line": {"id": line}}} if file else {"id": ""}
    symbol_type: dict[str, Any] = {"id": type_id}
    if returns is not None:
        symbol_type["namedSub"] = {"return_type": {"id": returns}}
    entry = {
        "module": module,
        "location": location,
        "value": {"id": value},
        "isFileLocal": local,
        "isStaticLifetime": static,
        "isExtern": extern,
        "isType": is_type,
        "type": symbol_type,
    }
    if base is not None:
        entry["baseName"] = base
    return entry


def output(table: dict[str, dict[str, Any]], *extra: dict[str, Any]) -> str:
    named = {name: {"baseName": entry.get("baseName", name.split("::")[-1].split("$")[0]), **entry} for name, entry in table.items()}
    return json.dumps([{"program": "goto-instrument"}, *extra, {"symbolTable": named}])


def parsed(table: dict[str, dict[str, Any]]) -> SymbolTable:
    result = parse_symbol_table(output(table))
    assert not isinstance(result, str), result
    return result


HARNESS_ALONE = {
    "main": symbol(HARNESS_MODULE, HARNESS, "7"),
    "helper": symbol(HARNESS_MODULE, HARNESS, "3"),
    "leanc_claimed_calls": symbol(HARNESS_MODULE, HARNESS, "1", value="nil", local=True, static=True, type_id="signedbv", returns=None),
    "tally_below": symbol(HARNESS_MODULE, "include/tally.h", "4", value="nil"),
    "__CPROVER_rounding_mode": symbol(HARNESS_MODULE, "<built-in-additions>", value="constant", static=True),
    "main::1::s": symbol(HARNESS_MODULE, HARNESS, "9", value="nil", type_id="signedbv", returns=None),
    "tag-state": symbol(HARNESS_MODULE, HARNESS, "2", value="nil", is_type=True, type_id="struct", returns=None),
    "external": symbol(HARNESS_MODULE, HARNESS, "4", value="nil", static=True, extern=True, type_id="signedbv", returns=None),
}
LINKED = {
    **HARNESS_ALONE,
    "tally_below": symbol(HARNESS_MODULE, EDITABLE, "3"),
    "tally_clear": symbol(EDITABLE_MODULE, EDITABLE, "27", returns="empty"),
}


def test_parse_rejects_unusable_output():
    assert "not valid JSON" in parse_symbol_table("{")
    assert "not a JSON list" in parse_symbol_table("{}")
    assert "expected one symbolTable" in parse_symbol_table(json.dumps([{"program": "goto-instrument"}]))
    error = {"messageType": "ERROR", "messageText": "failed to read"}
    assert "reported errors" in parse_symbol_table(output({}, error))
    assert "is not a JSON object" in parse_symbol_table(json.dumps([{"symbolTable": {"x": 3}}]))


def test_trusted_definitions_keep_only_named_definitions_of_the_unit():
    definitions = trusted_definitions(parsed(HARNESS_ALONE), HARNESS_MODULE)
    assert sorted(definitions) == ["helper", "leanc_claimed_calls", "main"]


def test_trusted_definitions_ignore_other_modules():
    assert trusted_definitions(parsed(HARNESS_ALONE), EDITABLE_MODULE) == {}


def test_clean_link_has_no_capture_problem():
    trusted = trusted_definitions(parsed(HARNESS_ALONE), HARNESS_MODULE)
    assert capture_problems(parsed(LINKED), [trusted], [EDITABLE]) == []


def test_link_rename_of_a_trusted_name_is_a_problem():
    trusted = trusted_definitions(parsed(HARNESS_ALONE), HARNESS_MODULE)
    linked = {**LINKED, "helper$link1": symbol(EDITABLE_MODULE, EDITABLE, "3", base="helper", local=True)}
    problems = capture_problems(parsed(linked), [trusted], [EDITABLE])
    assert len(problems) == 1
    assert "helper$link1" in problems[0] and "link-time rename" in problems[0]


def test_a_static_editable_twin_of_a_static_harness_function_stays_a_problem():
    harness = {**HARNESS_ALONE, "helper": symbol(HARNESS_MODULE, HARNESS, "3", local=True)}
    trusted = trusted_definitions(parsed(harness), HARNESS_MODULE)
    linked = {**harness, "tally_below": LINKED["tally_below"], "helper$link1": symbol(EDITABLE_MODULE, EDITABLE, "3", base="helper", local=True)}
    problems = capture_problems(parsed(linked), [trusted], [EDITABLE])
    assert len(problems) == 1 and "helper$link1" in problems[0]
    assert RENAME_REMEDY in problems[0]


def test_trusted_name_bound_to_an_editable_definition_is_a_problem():
    trusted = trusted_definitions(parsed(HARNESS_ALONE), HARNESS_MODULE)
    linked = {
        **LINKED,
        "helper": symbol(EDITABLE_MODULE, EDITABLE, "3", local=True),
        "helper$link1": symbol(HARNESS_MODULE, HARNESS, "3", base="helper"),
    }
    problems = capture_problems(parsed(linked), [trusted], [EDITABLE])
    assert any(f"is bound to a definition at {EDITABLE}:3" in problem for problem in problems)
    assert any("helper$link1" in problem for problem in problems)


@pytest.mark.parametrize(
    "rebound, shown",
    [
        (symbol(EDITABLE_MODULE, EDITABLE, "3"), f"{EDITABLE}:3"),
        (symbol(HARNESS_MODULE, HARNESS, "4"), f"{HARNESS}:4"),
        (symbol(HARNESS_MODULE, HARNESS, "3", local=True), f"{HARNESS}:3"),
        (symbol(HARNESS_MODULE, HARNESS, "3", value="nil"), f"{HARNESS}:3"),
    ],
    ids=["other_file", "other_line", "file_local_flipped", "definition_dropped"],
)
def test_trusted_name_bound_to_any_other_definition_is_exactly_one_problem(rebound, shown):
    trusted = trusted_definitions(parsed(HARNESS_ALONE), HARNESS_MODULE)
    problems = capture_problems(parsed({**LINKED, "helper": rebound}), [trusted], [EDITABLE])
    assert problems == [f"trusted symbol helper defined at {HARNESS}:3 is bound to a definition at {shown} after linking"]


def test_missing_trusted_symbol_is_a_problem():
    trusted = trusted_definitions(parsed(HARNESS_ALONE), HARNESS_MODULE)
    linked = {name: entry for name, entry in LINKED.items() if name != "helper"}
    assert any("missing after linking" in problem for problem in capture_problems(parsed(linked), [trusted], [EDITABLE]))


@pytest.mark.parametrize("name", ["leanc_hook", "tally_below::1::leanc_tmp", "LEANC_SHADOW"])
def test_editable_reserved_names_are_a_problem(name):
    linked = {**LINKED, name: symbol(EDITABLE_MODULE, EDITABLE, "5", local=True)}
    problems = capture_problems(parsed(linked), [], [EDITABLE])
    assert len(problems) == 1
    assert "must not define names starting with leanc_" in problems[0]


def test_reserved_names_outside_editable_files_are_allowed():
    assert capture_problems(parsed(LINKED), [], [EDITABLE]) == []


def test_claimed_functions_must_be_global_editable_definitions():
    linked = {
        **LINKED,
        "static_one": symbol(EDITABLE_MODULE, EDITABLE, "8", local=True),
        "trusted_one": symbol(HARNESS_MODULE, HARNESS, "8"),
        "declared_only": symbol(EDITABLE_MODULE, EDITABLE, "5", value="nil"),
    }
    names = ["tally_below", "static_one", "trusted_one", "declared_only", "absent"]
    problems = claimed_problems(parsed(linked), names, [EDITABLE], HARNESS)
    assert [problem.split(" ")[2] for problem in problems] == ["static_one", "trusted_one", "declared_only", "absent"]


def test_main_must_come_from_the_harness():
    linked = {**LINKED, "main": symbol(EDITABLE_MODULE, EDITABLE, "40")}
    problems = claimed_problems(parsed(linked), ["tally_below"], [EDITABLE], HARNESS)
    assert problems == [f"main() must be defined by the harness {HARNESS}, found {EDITABLE}:40"]
    for harness_main in ({}, {"main": symbol(HARNESS_MODULE, HARNESS, "40", value="nil")}):
        linked = {name: entry for name, entry in LINKED.items() if name != "main"} | harness_main
        assert len(claimed_problems(parsed(linked), ["tally_below"], [EDITABLE], HARNESS)) == 1


def test_a_claimed_name_of_an_object_is_no_claimed_function():
    linked = {**LINKED, "tally_max": symbol(EDITABLE_MODULE, EDITABLE, "8", static=True, type_id="signedbv", returns=None)}
    (problem,) = claimed_problems(parsed(linked), ["tally_max"], [EDITABLE], HARNESS)
    assert "tally_max has no definition" in problem


def test_return_kinds_distinguish_void():
    kinds = return_kinds(parsed(LINKED), ["tally_below", "tally_clear"])
    assert kinds == {"tally_below": ReturnKind.VALUE, "tally_clear": ReturnKind.VOID}


def test_unreadable_return_type_is_reported():
    linked = {**LINKED, "tally_below": symbol(HARNESS_MODULE, EDITABLE, "3", returns=None)}
    assert "not readable" in return_kinds(parsed(linked), ["tally_below"])
    assert "not readable" in return_kinds(parsed(LINKED), ["absent"])


def _trusted_unit(**entries: dict[str, Any]) -> SymbolTable:
    return trusted_definitions(parsed(entries), HARNESS_MODULE)


@pytest.mark.parametrize(
    "editable_entry",
    [
        symbol(EDITABLE_MODULE, EDITABLE, "9"),
        symbol(EDITABLE_MODULE, EDITABLE, "9", local=True),
        symbol(EDITABLE_MODULE, EDITABLE, "9", value="nil", static=True, type_id="signedbv", returns=None),
        symbol(EDITABLE_MODULE, EDITABLE, "9", value="constant", static=True, type_id="signedbv", returns=None),
        symbol(EDITABLE_MODULE, HARNESS, "4"),
    ],
)
@pytest.mark.parametrize(
    "trusted_entry",
    [
        symbol(HARNESS_MODULE, HARNESS, "4"),
        symbol(HARNESS_MODULE, HARNESS, "4", local=True),
        symbol(HARNESS_MODULE, HARNESS, "4", value="nil", static=True, type_id="signedbv", returns=None),
    ],
)
def test_a_name_both_a_trusted_unit_and_an_editable_unit_define_is_reported_whatever_the_linkage(
    trusted_entry, editable_entry
):
    problems = redefined_trusted(parsed({"shared": editable_entry}), [_trusted_unit(shared=trusted_entry)])
    where = f"{editable_entry['location']['namedSub']['file']['id']}:{editable_entry['location']['namedSub']['line']['id']}"
    assert problems == [f"shared is defined by the trusted units at {HARNESS}:4 and by the editable sources at {where}"]


@pytest.mark.parametrize(
    "editable_name, editable_entry",
    [
        ("shared", symbol(EDITABLE_MODULE, EDITABLE, "9", value="nil", static=True, extern=True, type_id="signedbv")),
        ("shared", symbol(EDITABLE_MODULE, EDITABLE, "9", value="nil")),
        ("shared", symbol(EDITABLE_MODULE, EDITABLE, "9", is_type=True)),
        ("shared", symbol(EDITABLE_MODULE, "<built-in-additions>", "9")),
        ("user::shared", symbol(EDITABLE_MODULE, EDITABLE, "9", value="nil", static=True, type_id="signedbv")),
        ("other", symbol(EDITABLE_MODULE, EDITABLE, "9")),
    ],
)
def test_declarations_types_locals_and_other_names_are_not_redefinitions(editable_name, editable_entry):
    trusted = _trusted_unit(shared=symbol(HARNESS_MODULE, HARNESS, "4"))
    assert redefined_trusted(parsed({editable_name: editable_entry}), [trusted]) == []


def test_every_trusted_unit_is_compared_and_names_are_listed_in_order():
    models = trusted_definitions(parsed({"memcpy": symbol("trusted_0_models", "models.c", "2")}), "trusted_0_models")
    harness = _trusted_unit(zeta=symbol(HARNESS_MODULE, HARNESS, "4"), alpha=symbol(HARNESS_MODULE, HARNESS, "5"))
    editable = parsed({name: symbol(EDITABLE_MODULE, EDITABLE, "9") for name in ("zeta", "memcpy", "alpha")})
    assert [problem.split()[0] for problem in redefined_trusted(editable, [models, harness])] == ["memcpy", "alpha", "zeta"]


def test_unit_definitions_keep_file_local_and_tentative_definitions():
    kept = unit_definitions(
        parsed(
            {
                "fn": symbol(EDITABLE_MODULE, EDITABLE),
                "hidden": symbol(EDITABLE_MODULE, EDITABLE, local=True),
                "tentative": symbol(EDITABLE_MODULE, EDITABLE, value="nil", static=True, type_id="signedbv"),
                "declared": symbol(EDITABLE_MODULE, EDITABLE, value="nil", static=True, extern=True, type_id="signedbv"),
                "fn::1::x": symbol(EDITABLE_MODULE, EDITABLE, value="nil", static=True, type_id="signedbv"),
            }
        )
    )
    assert sorted(kept) == ["fn", "hidden", "tentative"]


PSEUDO_FILE = "<reference>"
BUILTIN_FILE = "<built-in-additions>"


def test_a_definition_without_a_real_file_is_unlocated_unless_cbmc_defines_that_name_itself():
    table = parsed(
        {
            **HARNESS_ALONE,
            "__CPROVER__start": symbol("", None),
            "__CPROVER_initialize": symbol(HARNESS_MODULE, BUILTIN_FILE),
            "__CPROVER_architecture_os": symbol(HARNESS_MODULE, "<builtin-architecture-strings>", value="constant", static=True),
            "__CPROVER_assert": symbol(HARNESS_MODULE, BUILTIN_FILE, "2"),
            "__CPROVER_custom": symbol(HARNESS_MODULE, BUILTIN_FILE, "3"),
            "__CPROVER_assume": symbol(HARNESS_MODULE, BUILTIN_FILE, value="nil"),
            "hidden": symbol(HARNESS_MODULE, PSEUDO_FILE, "3"),
            "nowhere": symbol(HARNESS_MODULE, None),
            "tentative": symbol(HARNESS_MODULE, PSEUDO_FILE, "7", value="nil", static=True, type_id="signedbv", returns=None),
            "declared_only": symbol(HARNESS_MODULE, PSEUDO_FILE, "4", value="nil"),
            "tag-hidden": symbol(HARNESS_MODULE, PSEUDO_FILE, "5", is_type=True, type_id="struct", returns=None),
            "hidden::1::local": symbol(HARNESS_MODULE, PSEUDO_FILE, "6", type_id="signedbv", returns=None),
            "helper::__CPROVER_assert": symbol(HARNESS_MODULE, BUILTIN_FILE, "8", value="nil", type_id="pointer", returns=None),
            "helper::__CPROVER_assert$object": symbol(HARNESS_MODULE, None, value="nil", type_id="empty", returns=None),
            "helper::1::__CPROVER_assume": symbol(HARNESS_MODULE, PSEUDO_FILE, "9", value="nil", type_id="pointer", returns=None),
            "helper::located::__CPROVER_assume": symbol(HARNESS_MODULE, HARNESS, "9", value="nil", type_id="pointer", returns=None),
        }
    )
    assert unlocated_definitions(table) == [
        "__CPROVER_assert is defined at <built-in-additions>:2",
        "__CPROVER_custom is defined at <built-in-additions>:3",
        "helper::1::__CPROVER_assume is declared at <reference>:9",
        "helper::__CPROVER_assert is declared at <built-in-additions>:8",
        "hidden is defined at <reference>:3",
        "nowhere is defined at no location",
        "tentative is defined at <reference>:7",
    ]


def test_every_listed_built_in_definition_carries_the_cprover_prefix():
    assert len(CBMC_BUILTIN_DEFINITIONS) == 28
    assert all(name.startswith("__CPROVER_") for name in CBMC_BUILTIN_DEFINITIONS)
