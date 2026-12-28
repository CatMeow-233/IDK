from __future__ import annotations

import json
import re

import pytest
from check_agreement_support import checked_text, whole_program
from front_end_words_support import run_in

from leanc.backends.cbmc.execution import ToolProblem
from leanc.backends.syntax_trees import AST_DUMP_FLAGS
from leanc.rules.array_indexes import UNKNOWN_ELEMENTS
from leanc.rules.clang_tree import CODE_IN_A_TYPE, RefusedCode, integer_types, nodes, parsed_tree, spelled_type, with_shown_code
from leanc.rules.inserted_checks import CUT_POINTER, NO_TRUTH_VALUE, OUTSIDE_THE_ARRAY, OUTSIDE_THE_NAMED_ARRAY, OUTSIDE_THE_POINTED_ARRAY
from leanc.rules.member_arrays import ElementKinds
from leanc.rules.pointer_sources import is_a_pointer, is_an_array
from leanc.rules.typeof_types import names_of_types
from leanc.toolchain.tools import find_cbmc, find_clang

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


@pytest.mark.parametrize("other", ["char *", "int *"])
def test_a_text_behind_a_typeof_is_refused_whatever_the_declarations_tell(tmp_path, other):
    use = "int puts(const char *); int f(struct s *s, int k) { return puts(&s->shown[k]); }"
    text = f"{DECLARATIONS}struct s {{ __typeof__(*text) shown[2]; }}; {use} int g({other}text) {{ return text != 0; }}\n"
    problem = checked_text(tmp_path, text, ()).text
    assert isinstance(problem, ToolProblem) and UNKNOWN_ELEMENTS.format(code="&s->shown[k]") in problem.summary


ELEMENTS = {
    "plain": {}, "typedef": {"char *": "text_t", "int": "number_t", "_Bool": "flag_t", "struct inner": "inner_t"},
    "typeof": {"char *": "__typeof__(text)", "int": "__typeof__(table[199])", "_Bool": "__typeof__(*flag)", "struct inner": "__typeof__(*in)"},
    "zero": {"int": "__typeof__(table[0])"},
    "unknown": {"char *": "__typeof__(text + 0)", "int": "__typeof__(number + 0)", "_Bool": "__typeof__(*(flag + 0))", "struct inner": "__typeof__(*(in + 0))"},
}
SHAPES = {
    "index": ("struct s@ { <int> data[8]; int next; };", "struct s@ s = {{0}}; s.next = 5; struct s@ *p = &s; p->data[k] = 1;", {10: OUTSIDE_THE_ARRAY, 8: None}),
    "neighbour": ("struct s@ { <int> data[2], next[2]; };", "struct s@ s = {{0}}; int *p = s.data; p[k] = 1;", {4: OUTSIDE_THE_POINTED_ARRAY, 2: None}),
    "text": (
        "struct s@ { <char *> parts[2]; }; struct names@ { char first[4], second[8]; }; static void grow@(char **parts, int k) { strcat(parts[k & 1], &\"aaaa\"[4 - k]); }",
        "struct names@ names = {\"\", \"\"}; struct s@ s = {{names.first, names.first}}; grow@(s.parts, k);", {5: OUTSIDE_THE_NAMED_ARRAY, 4: None},
    ),
    "cut pointer": ("struct s@ { <char *> parts[2]; };", "struct s@ s = {{0}}, from = {{&letter, &letter}}; memcpy(s.parts, from.parts, 8 * k + LIMIT - 2);", {3: CUT_POINTER, 2: None}),
    "cut struct": ("struct s@ { <struct inner> all[2]; };", "struct s@ s = {{{0}}}, from = {{{&letter, 1}}}; memcpy(s.all, from.all, 16 * k + LIMIT - 1);", {2: CUT_POINTER, 1: None}),
    "cut member": (
        "struct s@ { int n; <char *> parts[2]; };", "struct s@ s = {0}, from = {1, {&letter}}, *to = &s; memcpy(to, &from, 24 * k + LIMIT);", {12: CUT_POINTER, 4: None, 16: None},
    ),
    "truth value": (
        "struct s@ { <_Bool> on[2]; };", "struct s@ s = {{0}}; unsigned char raw[2] = {LIMIT, 1}; memcpy(s.on, raw, 2); if (s.on[0]) k = 1;", {3: NO_TRUTH_VALUE, 1: None},
    ),
    "part of a number": ("struct s@ { <int> data[4]; };", "struct s@ s = {{0}}, from = {{1}}; memcpy(s.data, from.data, k + 1);", {6: None}),
}
Case = tuple[str, str, int]


def _cases() -> list[Case]:
    return [(shape, form, limit) for shape, (declared, _, limits) in SHAPES.items() for form in ELEMENTS for limit in limits if form != "zero" or "<int>" in declared]


def _function(number: int, case: Case) -> str:
    shape, form, limit = case
    declared, code, _ = SHAPES[shape]
    declared = re.sub(r"<(.*?)>", lambda element: ELEMENTS[form].get(element[1], element[1]), declared)
    body = f"static void case@(void) {{ int k; __CPROVER_assume(0 <= k && k < {limit if 'LIMIT' not in code else 2}); {code.replace('LIMIT', str(limit))} }}"
    return f"{declared} {body}\n".replace("@", f"_{number}")


@pytest.mark.usefixtures("needs_cbmc")
def test_an_element_type_has_the_same_checks_however_it_is_written(tmp_path):
    cases = _cases()
    calls = " ".join(f"case_{number}();" for number in range(len(cases)))
    text = f"{DECLARATIONS}{''.join(_function(number, case) for number, case in enumerate(cases))}int main(void) {{ {calls} return 0; }}\n"
    (tmp_path / "model.i").write_text(whole_program(checked_text(tmp_path, text, ())), encoding="utf-8")
    done = run_in(tmp_path, [str(find_cbmc()), "model.i", "--unwind", "34", "--unwinding-assertions", "--object-bits", "14"])
    assert "VERIFICATION" in done.stdout and ".unwind." not in "".join(re.findall(r"^.*FAILURE$", done.stdout, re.MULTILINE)), done.stdout[-1500:]
    found: dict[Case, set[str]] = {case: set() for case in cases}
    for number, failure in re.findall(r"^\[[a-z]+_(\d+)\.assertion\.\d+\] line \d+ (.*): FAILURE$", done.stdout, re.MULTILINE):
        found[cases[int(number)]].add(failure)
    assert found == {(shape, form, limit): {failure} - {None} for shape, form, limit in cases for failure in [SHAPES[shape][2][limit]]}


KINDS = {
    "char letters[2]": 0, "int numbers[2]": 0, "_Bool flags[2]": 0, "double shares[2]": 0, "enum { RED } colours[2]": 0, "int table[2][2]": 1, "char *texts[2]": 1,
    "int (*calls[2])(void)": 1, "int (*rows[2])[3]": 1, "struct { int n; } structs[2]": 2, "union { int n; char *at; } unions[2]": 2,
}
MEMBER_RE = re.compile(r"(\w+)\[2\]")


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("compiler", [str(find_clang()), "gcc"])
def test_cbmc_and_the_compilers_give_the_kinds_that_the_checks_ask_for_the_same_numbers(tmp_path, compiler):
    asked = [f"__builtin_classify_type(*(kinds->{MEMBER_RE.search(member)[1]}))" for member in KINDS]
    claims = [f"({kind} == 5) == {number == 1:d} && ({kind} >= 12) == {number == 2:d}" for kind, number in zip(asked, KINDS.values())]
    program = f"struct kinds {{ {'; '.join(KINDS)}; }}; int main(void) {{ struct kinds *kinds = 0; {{}} return kinds != 0; }}\n"
    (tmp_path / "native.c").write_text(program.replace("{}", " ".join(f"if (!({claim})) return 1;" for claim in claims)), encoding="utf-8")
    built = run_in(tmp_path, [compiler, "-w", "-o", "native", "native.c"])
    assert built.returncode == 0 and run_in(tmp_path, ["./native"]).returncode == 0, built.stderr
    (tmp_path / "kinds.c").write_text(program.replace("{}", " ".join(f'__CPROVER_assert({claim}, "kind");' for claim in claims)), encoding="utf-8")
    assert "VERIFICATION SUCCESSFUL" in run_in(tmp_path, [str(find_cbmc()), "kinds.c"]).stdout
