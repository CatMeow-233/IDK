from __future__ import annotations

import re
from collections.abc import Iterable
from itertools import count
from pathlib import Path

from leanc.backends.cbmc.replay_request import constants_spelled_in
from leanc.backends.wp.gate_state import WpGate
from leanc.lang.clang_ast import FUNCTION_DECL, INNER_KEY, KIND_KEY, NAME_KEY, PLACE_KEY, RECORD_DECL, TYPEDEF_DECL
from leanc.rules.clang_nodes import PARAMETER_DECL, is_in_the_project

FIELD_DECL = "FieldDecl"
MOST_POINTERS_ON_A_PATH = 3
QUALIFIER_RE = re.compile(r"\b(?:const|volatile|restrict|_Atomic)\b *")
QUALIFIERS_OF_THE_POINTER_RE = re.compile(r"(?<=\*)(?:const|volatile|restrict|_Atomic| )+(?=$|\))")
LENGTHS = r"(?P<lengths>(?:\[\d+\])+)"
ARRAY_RE = re.compile(rf"(?P<element>[^()\[\]]+?) *{LENGTHS}")
POINTER_RE = re.compile(rf"(?P<pointed>.*?) *(?:\*|\(\*\){LENGTHS})")
SCALAR_RE = re.compile(r"(?:signed |unsigned )?(?:char|short|int|long|long long|__int128)|_Bool|float|double|long double|enum \w+")
REAL_RE = re.compile(r"(?<![\w.])(?:\d+\.\d*|\.\d+|\d+(?=[eE]))(?:[eE][+-]?\d+)?(?![\w.])")
BITS_TEXT = '{{ uint64_t value; leanc_fill_integers("{shown}", &value, sizeof value, 1, ({place} = -1) > 0, {bits}); {place} = value; }}'
CALL_TEXT = """\
#include <stddef.h>
#include "{header}"
int leanc_next_input(int count, char **arguments);
void leanc_fill_arguments(void);
void leanc_call_returned(void);
{declared}
int main(int count, char **arguments)
{{
    if (!leanc_next_input(count, arguments)) return 0;
    leanc_fill_arguments();
    {target}({arguments});
    leanc_call_returned();
    return 0;
}}
"""
INPUTS_TEXT = """\
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include "{header}"
void leanc_fill_integers(const char *name, void *to, size_t size, size_t count, int is_unsigned, int bits);
void leanc_fill_reals(const char *name, void *to, size_t size, size_t count, int is_unsigned, int bits);
void *leanc_block(const char *name, const char *type, size_t size, size_t *count);
#define FILL(name, first, count) \\
    _Generic((first), float: leanc_fill_reals, double: leanc_fill_reals, long double: leanc_fill_reals, default: leanc_fill_integers) \\
    (name, (void *)&(first), sizeof(first), count, (__typeof__(first))-1 > 0, (__typeof__(first))2 == 1 ? 1 : 64)
const uint64_t leanc_integers[] = {{{integers}}};
const size_t leanc_integer_count = sizeof leanc_integers / sizeof *leanc_integers;
const double leanc_reals[] = {{{reals}}};
const size_t leanc_real_count = sizeof leanc_reals / sizeof *leanc_reals;
{defined}
void leanc_fill_arguments(void)
{{
{statements}
}}
"""


def _type(node: dict) -> str:
    return node["type"]["qualType"]


def _unqualified(spelled: str) -> str:
    return QUALIFIER_RE.sub("", spelled).strip()


class _Filling:
    def __init__(self, declarations: Iterable[dict], editable: Iterable[str]):
        self.numbers = count()
        self.typedefs: dict[str, str] = {}
        self.records: dict[str, dict] = {}
        complete = [node for node in declarations if node[KIND_KEY] == RECORD_DECL and node.get("completeDefinition")]
        visible = {node["id"]: node for node in complete if is_in_the_project(node) and node[PLACE_KEY][0] not in editable}
        self.records |= {f"{node['tagUsed']} {node.get(NAME_KEY)}": node for node in visible.values()}
        for node in declarations:
            if node[KIND_KEY] == TYPEDEF_DECL:
                self.typedefs[node[NAME_KEY]] = _unqualified(_type(node))
                tags = [visible.get(child.get("ownedTagDecl", {}).get("id")) for child in node.get(INNER_KEY, [])]
                self.records |= {node[NAME_KEY]: record for record in tags if record is not None and NAME_KEY not in record}

    def resolved(self, spelled: str) -> str:
        spelled = _unqualified(spelled)
        while spelled in self.typedefs and spelled not in self.records:
            spelled = self.typedefs[spelled]
        return spelled

    def statements(self, first: str, length: str, spelled: str, shown: str, pointers: int = 0) -> list[str]:
        spelled = self.resolved(spelled)
        array, pointer = ARRAY_RE.fullmatch(spelled), POINTER_RE.fullmatch(spelled)
        if array is not None:
            cell = first + "[0]" * array["lengths"].count("[")
            return self.statements(cell, f"({length}) * sizeof({first}) / sizeof({cell})", array["element"], f"{shown}[]", pointers)
        if SCALAR_RE.fullmatch(spelled):
            return [f'FILL("{shown}", {first}, {length});']
        index = f"i{next(self.numbers)}"
        place = f"(&{first})[{index}]"
        if pointer is not None:
            filled = self.pointer(place, self.resolved(pointer["pointed"] + (pointer["lengths"] or "")), shown, pointers + 1)
        else:
            filled = self.members(f"(*({spelled} *)&{place})", self.records.get(spelled), shown, pointers)
        return [f"for (size_t {index} = 0; {index} < {length}; {index}++) {{", *filled, "}"]

    def pointer(self, place: str, pointed: str, shown: str, pointers: int) -> list[str]:
        pointed = "unsigned char" if pointed == "void" else pointed
        is_an_object = pointed in self.records or any(shape.fullmatch(pointed) for shape in (SCALAR_RE, POINTER_RE, ARRAY_RE))
        if pointers > MOST_POINTERS_ON_A_PATH or not is_an_object:
            return []
        number = next(self.numbers)
        block, length = f"b{number}", f"n{number}"
        return [
            f"size_t {length};",
            f'__typeof__({pointed}) *{block} = leanc_block("{shown}", "{pointed}", sizeof *{block}, &{length});',
            f"memcpy((void *)&{place}, &{block}, sizeof {block});",
            *self.statements(f"{block}[0]", length, pointed, f"{shown}[]", pointers),
        ]

    def members(self, place: str, record: dict | None, shown: str, pointers: int) -> list[str]:
        named = [node for node in record[INNER_KEY] if node[KIND_KEY] == FIELD_DECL and node.get(NAME_KEY)] if record is not None else []
        filled = [
            [BITS_TEXT.format(shown=f"{shown}.{node[NAME_KEY]}", bits=node[INNER_KEY][0]["value"], place=f"{place}.{node[NAME_KEY]}")]
            if node.get("isBitfield")
            else self.statements(f"{place}.{node[NAME_KEY]}", "1", _type(node), f"{shown}.{node[NAME_KEY]}", pointers)
            for node in named if not (node.get("isBitfield") and QUALIFIER_RE.search(_type(node)))
        ]
        return [line for lines in (filled[:1] if record and record["tagUsed"] == "union" else filled) for line in lines]


def input_sources(gate: WpGate, root: Path) -> dict[str, str] | None:
    declarations = [node for unit in gate.declarations.values() for node in unit]
    target = next((node for node in declarations if node[KIND_KEY] == FUNCTION_DECL and node[NAME_KEY] == gate.target), None)
    if target is None or target.get("variadic"):
        return None
    filling = _Filling(declarations, gate.declarations)
    parameters = [node for node in target.get(INNER_KEY, []) if node[KIND_KEY] == PARAMETER_DECL]
    declared, filled = [], []
    for number, node in enumerate(parameters):
        spelled = QUALIFIERS_OF_THE_POINTER_RE.sub("", _type(node)) if "*" in _type(node) else _unqualified(_type(node))
        declared.append(f"__typeof__({spelled}) leanc_argument_{number};")
        filled.append("\n".join(filling.statements(f"leanc_argument_{number}", "1", spelled, node.get(NAME_KEY, f"argument {number + 1}"))))
    texts = [*gate.headers.values(), *((gate.snapshot / rel).read_text(encoding="utf-8", errors="replace") for rel in gate.declarations)]
    header = root / gate.contracts[0].file
    return {
        "call.c": CALL_TEXT.format(
            header=header, target=gate.target, declared="\n".join(f"extern {line}" for line in declared),
            arguments=", ".join(f"leanc_argument_{number}" for number in range(len(parameters))),
        ),
        "inputs.c": INPUTS_TEXT.format(
            header=header, defined="\n".join(declared),
            integers=", ".join(f"{value}u" for value in constants_spelled_in(texts)) or "0",
            reals=", ".join(sorted({found.group() for text in texts for found in REAL_RE.finditer(text)})) or "0",
            statements="\n".join(sorted(filled, key=lambda lines: "leanc_block" not in lines)),
        ),
    }
