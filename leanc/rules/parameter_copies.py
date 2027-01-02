from __future__ import annotations

import re
from collections.abc import Iterator

from leanc.lang.clang_ast import FUNCTION_BODY_KIND, FUNCTION_DECL
from leanc.rules.clang_nodes import CALL, PARAMETER_DECL, REFERENCE, callee_name, inner, nodes, parts_of_the_object, taken_addresses
from leanc.rules.clang_tree import RefusedCode, Wrap, shown_code, source_offset
from leanc.rules.inserted_checks import INSERTED_PREFIX
from leanc.rules.object_lifetimes import COMPOUND_LITERAL, declared_in
from leanc.rules.writable_literals import kept_addresses

__all__ = ["GIVEN_PREFIX", "STARTS_THE_OTHER_ARGUMENTS", "object_of", "parameter_copies"]

GIVEN_PREFIX = f"{INSERTED_PREFIX}given_"
ENTRY_POINT = "main"
VA_START = "va_start"
STARTS_THE_OTHER_ARGUMENTS = (
    "`{code}` names the parameter `{name}`, whose address the function also takes: CBMC lets a pointer to a parameter outlive the call, and "
    "Lean C cannot replace this one by a variable; copy `{name}` to a variable and take the address of that"
)


def object_of(place: dict) -> str | None:
    named = next((part for part in parts_of_the_object(place) if part["kind"] in (REFERENCE, CALL, COMPOUND_LITERAL)), {})
    return named.get("referencedDecl", {}).get("id")


def _pointed_to(function: dict) -> list[dict]:
    kept = {id(address) for address in kept_addresses(function)}
    taken = {object_of(inner(address)[0]) for address in taken_addresses(function) if id(address) in kept}
    return [node for node in inner(function) if node["kind"] == PARAMETER_DECL and node["id"] in taken]


def _refuse_a_start_of_other_arguments(function: dict, copied: list[dict], text: str) -> None:
    names = {parameter["id"]: parameter["name"] for parameter in copied}
    for call in nodes(function):
        if call["kind"] == CALL and (callee_name(call) or "").endswith(VA_START):
            for part in nodes(call):
                name = names.get(part.get("referencedDecl", {}).get("id"))
                if name is not None:
                    raise RefusedCode(STARTS_THE_OTHER_ARGUMENTS.format(code=shown_code(text, call), name=name), source_offset(call))


def _copy(kind: str, name: str, value: str) -> str:
    return f"__typeof__({kind}) {name} = {value};"


def _copies(function: dict, body: dict, text: str) -> Iterator[Wrap]:
    copied = _pointed_to(function)
    if not copied:
        return
    _refuse_a_start_of_other_arguments(function, copied, text)
    head = text.encode("utf-8")[source_offset(function) : source_offset(body)].decode("utf-8")
    names = [parameter["name"] for parameter in copied]
    own_copies = " ".join(_copy(GIVEN_PREFIX + name, name, GIVEN_PREFIX + name) for name in names)
    if all(len(re.findall(rf"(?<![\w$]){re.escape(name)}(?![\w$])", head)) == 1 for name in names):
        yield from (Wrap(parameter["loc"]["offset"], parameter["loc"]["offset"], GIVEN_PREFIX, "") for parameter in copied)
        yield declared_in(body, own_copies)
    else:
        given = " ".join(_copy(name, GIVEN_PREFIX + name, name) for name in names)
        yield Wrap(source_offset(body) + body["range"]["begin"]["tokLen"], source_offset(body, "end"), f" {given} {{ {own_copies}", "} ")


def parameter_copies(root: dict, text: str) -> tuple[Wrap, ...]:
    functions = [node for node in inner(root) if node["kind"] == FUNCTION_DECL and node["name"] != ENTRY_POINT]
    bodies = [(function, part) for function in functions for part in inner(function) if part["kind"] == FUNCTION_BODY_KIND]
    return tuple(copy for function, body in bodies for copy in _copies(function, body, text))
