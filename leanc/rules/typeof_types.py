from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Callable, Mapping

from leanc.rules.clang_nodes import inner
from leanc.rules.clang_tree import CODE_IN_A_TYPE, FIELD_DECL, RECORD_DECL, nodes, spelled_type, typedefs_of, with_shown_code

__all__ = ["is_a_typeof", "names_of_types"]

DECLARATION, POINTER, POINTER_TO_AN_ARRAY, OF_A_MEMBER, LENGTH = "Decl", "*", "(*)", ".", "["
_ELEMENT = r"\[[^][]*\]"
_TYPEOF_RE, _PLAIN_TYPE_RE = re.compile(rf"typeof(?P<is_code> ?)\((?P<code>{CODE_IN_A_TYPE}\w+)\)"), re.compile(r"[\w ]+\**")
_NAME_IN_ITS_NAME_SPACE_RE = re.compile(r"(?:\b(?:struct|union) |\.)?[^\W\d][\w$]*")
_PLACE_RE = re.compile(
    rf"(?P<stars>\**)(?:\((?P<cast>[\w ]+\**)\)[\w$]+|"
    rf"(?P<holder>(?:(?:[\w$]+|\([^()]*\))(?:{_ELEMENT})*\.)*)(?P<name>[\w$]+)(?P<elements>(?:{_ELEMENT})*))"
)

Declared = Mapping[str, Mapping[str, str]]


def is_a_typeof(spelled: str) -> bool:
    return _TYPEOF_RE.fullmatch(spelled) is not None


def _written_type(node: dict) -> str:
    return (node.get("type") or {}).get("qualType", "")


def _has_one_meaning(code: str, declared: Declared) -> bool:
    pending, names = [code], set()
    while pending:
        new = set(_NAME_IN_ITS_NAME_SPACE_RE.findall(with_shown_code(pending.pop()).replace("->", OF_A_MEMBER))) - names
        if any(len(declared.get(name, ())) > 1 for name in new):
            return False
        names |= new
        pending += [described for name in new for described in declared.get(name, ())]
    return True


def _behind(spelled: str) -> str:
    if POINTER_TO_AN_ARRAY in spelled:
        return re.sub(r" ?\(\*\)", "", spelled, count=1)
    if spelled.endswith(POINTER):
        return spelled.removesuffix(POINTER).strip()
    return re.sub(_ELEMENT, "", spelled, count=1).strip() if spelled.endswith("]") else ""


def _types_of_a_place(code: str, declared: Declared) -> set[str]:
    place = _PLACE_RE.fullmatch(code)
    if place is None:
        return set()
    named = declared.get(f"{OF_A_MEMBER * bool(place['holder'])}{place['name']}", {})
    types = {place["cast"]} if place["cast"] else set(named.values())
    for _ in range(len(place["stars"]) + (place["elements"] or "").count(LENGTH)):
        types = set(map(_behind, types))
    return set() if "" in types else types


def _types_of_typeofs(root: dict) -> dict[str, set[str]]:
    declared, seen = defaultdict(dict), defaultdict(set)
    if not any(CODE_IN_A_TYPE in _written_type(node) for node in nodes(root)):
        return {}
    for node in nodes(root):
        written = _written_type(node)
        if node["kind"] == RECORD_DECL and "name" in node and node.get("completeDefinition"):
            members = tuple((member.get("name"), _written_type(member)) for member in inner(node))
            declared[f"{node['tagUsed']} {node['name']}"][str(hash(members))] = ""
        elif node["kind"].endswith(DECLARATION) and written:
            described = f"{written} {node['type'].get('desugaredQualType', '')}"
            declared[f"{OF_A_MEMBER * (node['kind'] == FIELD_DECL)}{node.get('name')}"][described] = spelled_type(node["type"])
        for typeof in _TYPEOF_RE.finditer(written):
            shown = seen[typeof[0]]
            if spelled_type({"qualType": written}) == typeof[0] and "desugaredQualType" in node["type"]:
                shown.add(spelled_type(node["type"]))
    found = {}
    for typeof, types in seen.items():
        read = _TYPEOF_RE.fullmatch(typeof)
        code = with_shown_code(read["code"]).replace("->", OF_A_MEMBER)
        named = _types_of_a_place(code, declared) if read["is_code"] else set(filter(_PLAIN_TYPE_RE.fullmatch, [code]))
        if named or (types and _has_one_meaning(code, declared)):
            found[typeof] = named or types
    return found


def names_of_types(root: dict, meaning: Callable[[dict], str] = spelled_type) -> dict[str, set[str]]:
    return {**typedefs_of(root, meaning), **_types_of_typeofs(root)}
