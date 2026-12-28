from __future__ import annotations

import json
import re

import pytest
from check_agreement_support import checked_text
from front_end_words_support import run_in

from leanc.backends.cbmc.execution import ToolProblem
from leanc.backends.syntax_trees import AST_DUMP_FLAGS
from leanc.rules.clang_tree import CODE_IN_A_TYPE, RefusedCode, integer_types, nodes, parsed_tree, spelled_type, with_shown_code
from leanc.rules.member_arrays import ElementKinds
from leanc.rules.pointer_sources import is_a_pointer, is_an_array
from leanc.rules.typeof_types import names_of_types
from leanc.toolchain.tools import find_clang

pytestmark = pytest.mark.usefixtures("needs_clang")

DECLARATIONS = """typedef unsigned long size_t; char *strcat(char *, const char *); void *memcpy(void *, const void *, size_t); int size(const char *);
struct inner { char *at; int n; }; struct outer { struct inner in[2]; const struct inner *to; }; typedef struct inner inner_t; typedef char *text_t; typedef int number_t; typedef _Bool flag_t;
extern _Bool *flag; extern char letter, *text; extern int number, table[200], grid[3][4], (*row)[4]; extern struct outer one, *far; extern struct inner *in; extern text_t named;
"""
MEANINGS = {
    "text": "char *[2]", "*text": "char[2]", "letter": "char[2]", "table[199]": "int[2]", "*table": "int[2]", "table[')']": "int[2]", "grid[1]": "int[2][4]", "*grid[1]": "int[2]",
    "*row": "int[2][4]", "row[2][1]": "int[2]", "one.in[0]": "struct inner[2]", "far->to": "struct inner *[2]", "*far->to": "struct inner[2]", "far->in[1].at": "char *[2]",
    "(*far).in[0].n": "int[2]", "*(struct inner *)0": "struct inner[2]", "(unsigned char)1": "unsigned char[2]", "char *": "char *[2]", "struct inner": "struct inner[2]",
    "inner_t": "struct inner[2]", "named": "char *[2]", "*named": "char[2]",
}
WITHOUT_A_MEANING = ("letter + 1", "size(text)", "&letter", "\"[*\"[0]", "sizeof \"(\"", "*(far->in + 1)", "__typeof__(*text)", "__typeof__(letter + 1)", "char (*)[3]")
OF_TWO_FUNCTIONS = "int first(char **x) { struct { __typeof__(*x) shown[2]; } s = {{*x}}; return !s.shown; } int second(%s *x) { return !x; }"


def _tree(directory, text: str) -> tuple[dict, dict]:
    (directory / "unit.c").write_text(text, encoding="utf-8")
    done = run_in(directory, [str(find_clang()), "-w", "-std=gnu17", *AST_DUMP_FLAGS, "unit.c"])
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout), parsed_tree(done.stdout)


def _meaning(root: dict) -> str | None:
    [shown] = (spelled_type(node["type"]) for node in nodes(root) if node["kind"] == "FieldDecl" and node.get("name") == "shown")
    elements = ElementKinds(names_of_types(root), integer_types(char_is_unsigned=False))
    written_out = elements.written_out(shown)
    return None if elements.is_unknown(written_out.partition("[")[0].strip()) else written_out


def test_every_rule_reads_a_name_where_a_type_holds_the_operand_of_a_typeof(tmp_path):
    members = "".join(f"__typeof__({code}) member_{at}[2], *pointer_{at}; " for at, code in enumerate((*MEANINGS, *WITHOUT_A_MEANING)) if "char (*)[3]" != code)
    raw, read = _tree(tmp_path, f"{DECLARATIONS}struct shown {{ {members}}}; int f(struct shown *s) {{ return s->member_1[1] + *s->pointer_1; }}\n")
    types = [(first["type"], second["type"]) for first, second in zip(nodes(raw), nodes(read)) if "type" in first]
    assert all({key: with_shown_code(spelled) for key, spelled in named.items()} == described for described, named in types)
    of_a_typeof = [(described["qualType"], named) for described, named in types if "typeof" in described["qualType"]]
    assert len(of_a_typeof) > 2 * len(MEANINGS) and all(re.search(rf"typeof ?\((?!{CODE_IN_A_TYPE}[0-9a-f]+\))", named["qualType"]) is None for _, named in of_a_typeof)
    for written, named in of_a_typeof:
        node = {"type": named}
        assert "desugaredQualType" in named or (is_a_pointer(node), is_an_array(node)) == (written.endswith("*"), written.endswith("]")), written


@pytest.mark.parametrize("operand", MEANINGS)
def test_the_declarations_tell_what_a_typeof_names(tmp_path, operand):
    _, root = _tree(tmp_path, f"{DECLARATIONS}struct s {{ __typeof__({operand}) shown[2]; }};")
    assert _meaning(root) == MEANINGS[operand]


@pytest.mark.parametrize("operand", WITHOUT_A_MEANING)
def test_a_typeof_that_no_declaration_tells_is_unknown(tmp_path, operand):
    _, root = _tree(tmp_path, f"{DECLARATIONS}struct s {{ __typeof__({operand}) shown[2]; }};")
    assert _meaning(root) is None


def test_an_access_to_an_element_tells_what_the_typeof_names(tmp_path):
    _, root = _tree(tmp_path, f"{DECLARATIONS}struct s {{ __typeof__(letter + 1) shown[2]; }}; int f(struct s *s) {{ return s->shown[1]; }}")
    assert _meaning(root) == "int[2]"


@pytest.mark.parametrize("other, meaning", [("char *", "char *[2]"), ("char *const", "char *[2]"), ("int", None), ("char", None)])
def test_a_name_that_is_declared_with_two_types_tells_nothing(tmp_path, other, meaning):
    _, root = _tree(tmp_path, DECLARATIONS + OF_TWO_FUNCTIONS % other)
    assert _meaning(root) == meaning


@pytest.mark.parametrize("other, meaning", [("char", "int[2]"), ("long", None)])
def test_an_access_counts_only_if_the_names_in_the_operand_have_one_type(tmp_path, other, meaning):
    use = "int f(char x) { struct { __typeof__(x + 1) shown[2]; } s = {{x}}; return s.shown[0]; }"
    _, root = _tree(tmp_path, f"{use} int g({other} x) {{ return x != 0; }}")
    assert _meaning(root) == meaning


def test_a_message_shows_the_operand_again(tmp_path):
    assert str(RefusedCode(f"the type typeof ({CODE_IN_A_TYPE}{b'*far->to'.hex()})[2]")) == "the type typeof (*far->to)[2]"
    problem = checked_text(tmp_path, f"{DECLARATIONS}int f(char *p) {{ return !(__typeof__(*far->to) *)p; }}\n", ()).text
    assert isinstance(problem, ToolProblem) and "typeof (*far->to) *" in problem.summary
