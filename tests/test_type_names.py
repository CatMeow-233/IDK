from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from goto_pipeline_support import tool

from leanc.backends.cbmc.symbol_table import SHOW_SYMBOL_TABLE, SymbolTable, parse_symbol_table
from leanc.backends.inductive.type_names import types_of_two_meanings
from leanc.rules.loop_names import LoopNames


def _table(tmp_path: Path, name: str, text: str) -> SymbolTable:
    source, program = tmp_path / f"{name}.c", tmp_path / f"{name}.goto"
    source.write_text(text, encoding="utf-8")
    subprocess.run([tool("goto-cc"), "-c", "-o", str(program), str(source)], check=True, capture_output=True)
    table = parse_symbol_table(subprocess.run([tool("cbmc"), str(program), *SHOW_SYMBOL_TABLE], check=True, capture_output=True, text=True).stdout)
    assert isinstance(table, dict), table
    return table


VALUE = "enum kind { WHOLE, REAL };\nstruct value { enum kind kind; union { long whole; double real; } as; struct { int line; }; };\nstruct value one;\n"
OTHERS = {
    "the same struct behind other lines": ("struct point { int x, y; };\nstruct point p;\n", "\n\n\nstruct point { int x; int y; };\nstruct point p;\n", set()),
    "a struct with unnamed members": (VALUE, f"\n\n{VALUE}", set()),
    "another name of the same type": ("typedef int num;\nstruct cell { num v; };\nstruct cell c;\n", "struct cell { int v; };\nstruct cell c;\n", set()),
    "one type name for two types": ("typedef int num;\nstruct cell { num v; };\nstruct cell c;\n", "typedef long num;\nstruct cell { num v; };\nstruct cell c;\n", {"num", "tag-cell"}),
    "other members": ("struct cell { int v; };\nstruct cell c;\n", "struct cell { int w; };\nstruct cell c;\n", {"tag-cell"}),
    "a struct that the other file does not know": ("struct cell { int v; };\nstruct cell *c;\n", "struct cell;\nstruct cell *c;\n", set()),
    "an enum with other values": ("enum state { ON };\nenum state c;\n", "enum state { OFF, IDLE };\nenum state c;\n", {"tag-state"}),
    "one type name for two unnamed structs": (
        "typedef struct { int v; } node;\nstruct list { node *head; } l;\nnode n;\n", "typedef struct { short v; } node;\nstruct list { node *head; } l;\nnode n;\n",
        {"node", "tag-list"},
    ),
    "a struct around another struct": (
        "struct cell { int v; };\nstruct row { union { struct cell *at; int n; }; };\nstruct table { struct row *rows; };\nstruct plain { int n; };\nstruct table c; struct plain p;\n",
        "struct cell { long v; };\nstruct row { union { struct cell *at; int n; }; };\nstruct table { struct row *rows; };\nstruct plain { int n; };\nstruct table c; struct plain p;\n",
        {"tag-cell", "tag-row", "tag-table"},
    ),
}


@pytest.mark.parametrize("name", OTHERS)
def test_a_type_needs_a_name_of_its_own_only_where_cbmc_sees_two_types(tmp_path, needs_cbmc, name):
    *texts, renamed = OTHERS[name]
    one, other = (_table(tmp_path, f"unit{at}", text) for at, text in enumerate(texts))
    for table in (one, other):
        assert {name for name in types_of_two_meanings(table, [one, other]) if "#anon" not in name} == renamed


OWN = """struct node *p; union  node q; enum state s; struct __attribute__((packed, aligned(4))) node { int node; };
const char *t = "struct node num"; int node = (num)3; struct nodes; struct num; num f(num x) { return x + p->num + q . num; }
"""


def test_a_type_gets_its_own_name_at_every_place_of_the_code():
    names = LoopNames(taken={"node_in_second"}, names_of_types_only={"src/second.c": frozenset({"num"})})
    names.give_own_types("src/second.c", {"tag-node", "tag-state", "num", "word", "tag-#anon#ST[S32'v']"})
    names.give_own_types("src/first.c", ())
    assert names.types == {"src/second.c": {"tag-node": "node_in_second_2", "tag-state": "state_in_second", "num": "num_in_second"}}
    [conflict] = names.types_in_conflict
    assert conflict.startswith("src/second.c and another file use the type name word for two types")
    renamed = OWN.replace("struct node ", "struct node_in_second_2 ").replace("union  node", "union  node_in_second_2").replace("aligned(4))) node", "aligned(4))) node_in_second_2")
    renamed = renamed.replace("enum state", "enum state_in_second").replace("(num)", "(num_in_second)").replace("num f(num x)", "num_in_second f(num_in_second x)")
    assert names.with_own_types("src/second.c", OWN) == renamed.replace('"struct node_in_second_2 num"', '"struct node num"')
    assert names.with_own_types("src/first.c", OWN) == OWN and names.as_written("struct node_in_second_2") == "struct node"
