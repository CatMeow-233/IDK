from __future__ import annotations

import pytest
from clang_tree_support import syntax_tree

from leanc.rules.clang_nodes import Unit
from leanc.rules.clang_tree import wrapped
from leanc.rules.loop_names import LoopNames, ReadText, names_for_loops

LOOP = "for (int i = 0; i < n; i++) t += {0};"
TYPES = "struct day {{ const char *name; int n; }};\ntypedef int (*op)(int);\nstatic int one(int x) {{ return x; }}\n"


def read(tmp_path, name: str, text: str, in_clauses: frozenset[str] = frozenset()) -> ReadText:
    return ReadText(Unit(name, syntax_tree(tmp_path, text, name)), text, in_clauses)


def named(tmp_path, *units: tuple[str, str, set[str]], harness: str = "int main(void) { return 0; }\n") -> tuple[LoopNames, list[str]]:
    (tmp_path / "harness").mkdir(exist_ok=True)
    reads = [read(tmp_path, name, text, frozenset(clauses)) for name, text, clauses in units]
    names = names_for_loops(reads, read(tmp_path / "harness", "h.c", harness).unit)
    return names, [wrapped(one.text, names.wraps[one.unit.name]) for one in reads]


MOVED = {
    "static const int days[] = {31, 28};": "static const int days[]  __asm__(\"days_in_f\") = {31, 28};",
    "static const int days = 3;": "static const int days  __asm__(\"days_in_f\") = 3;",
    "static const char *const days[2] = {\"a\", \"=\"};": "static const char *const days[2]  __asm__(\"days_in_f\") = {\"a\", \"=\"};",
    "static const struct day days[] = {{.n = 1}};": "static const struct day days[]  __asm__(\"days_in_f\") = {{.n = 1}};",
    "static int (*const days[1])(int) = {one};": "static int (*const days[1])(int)  __asm__(\"days_in_f\") = {one};",
    "static const op days = one;": "static const op days  __asm__(\"days_in_f\") = one;",
}


@pytest.mark.parametrize("declared", MOVED)
def test_a_constant_of_a_looping_function_is_one_of_the_file(tmp_path, declared):
    head = TYPES.format()
    function = f"int f(int n)\n{{\n    {declared}\n    int t = 0;\n    {LOOP.format('(int)sizeof(days)')}\n    return t;\n}}\n"
    names, [text] = named(tmp_path, ("t.c", head + function, set()))
    assert MOVED[declared] in text and names.remedies == []
    at_file_scope = text.removeprefix(head).split("int f(int n)")[0]
    assert at_file_scope.startswith("static __typeof__(") and at_file_scope.endswith(") days_in_f; ") and "\n" not in at_file_scope


def test_a_constant_of_one_call_stays_as_it_is(tmp_path):
    text = f"int f(int n)\n{{\n    const int days[2] = {{1, 2}};\n    int t = 0;\n    {LOOP.format('days[1]')}\n    return t;\n}}\n"
    names, written = named(tmp_path, ("t.c", text, set()))
    assert written == [text] and names.remedies == []


def test_a_constant_of_a_function_without_a_loop_stays_as_it_is(tmp_path):
    text = "int f(int n)\n{\n    static const int days[2] = {1, 2};\n    return days[n & 1];\n}\n"
    assert named(tmp_path, ("t.c", text, set()))[1] == [text]


LEFT = {
    "a type of the function": "struct own { int n; }; static const struct own days[1] = {{1}};",
    "an unnamed type": "static const struct { int n; } days[1] = {{1}};",
    "a variable": "static int days[2] = {1, 2};",
    "a constant without a value": "static const int days[2];",
    "a constant with a name of its own": 'static const int days __asm__("own") = 3;',
}


@pytest.mark.parametrize("name", LEFT)
def test_an_object_that_cannot_move_is_named_in_the_message(tmp_path, name):
    text = f"int f(int n)\n{{\n    {LEFT[name]}\n    int t = 0;\n    {LOOP.format('(int)sizeof(days)')}\n    return t;\n}}\n"
    names, written = named(tmp_path, ("t.c", text, set()))
    assert written == [text]
    [remedy] = names.remedies
    assert "of that function, days at t.c:" in remedy and remedy.endswith("declare days at file scope")


FIRST = "static int kept;\nstatic int walk(int n);\nint a(int n) { return walk(n) + sizeof(kept); }\nstatic int walk(int n)\n{\n    for (int i = 0; i < n; i++) kept = i;\n    return kept;\n}\n"
SECOND = "static int kept;\nstatic int walk(int n) { kept = n; return kept; }\nint b(int n) { return walk(n); }\n"


def test_a_static_name_that_two_files_have_gets_a_name_of_its_own_where_a_contract_needs_it(tmp_path):
    names, [first, second] = named(tmp_path, ("src/first.c".replace("/", "_"), FIRST, {"kept", "i", "n"}), ("second.c", SECOND, set()))
    assert first == FIRST.replace("walk", "walk_in_src_first").replace("kept", "kept_in_src_first") and second == SECOND
    assert names.renamed == {"src_first.c": {"kept": "kept_in_src_first", "walk": "walk_in_src_first"}}
    assert names.as_written("walk_in_src_first") == "walk" and names.as_written("b") == "b"
    assert names.as_checked({"walk", "x"}) == {"walk", "walk_in_src_first", "x"}


def test_a_name_that_the_unit_already_uses_is_not_taken(tmp_path):
    taken = FIRST + "int walk_in_first;\n"
    _, [first, _] = named(tmp_path, ("first.c", taken, set()), ("second.c", SECOND, set()))
    assert "static int walk_in_first_2(int n);" in first and first.endswith("int walk_in_first;\n")


@pytest.mark.parametrize("harness", ["static int walk(int n) { return n; }\n", "int walk(int n);\n"])
def test_a_name_of_the_harness_stays_for_the_rule_about_trusted_names(tmp_path, harness):
    _, written = named(tmp_path, ("first.c", FIRST, set()), ("second.c", SECOND, set()), harness=harness)
    assert written == [FIRST, SECOND]


def test_a_name_that_is_also_a_local_one_is_named_in_the_message(tmp_path):
    text = FIRST + "int c(int kept) { return kept; }\n"
    names, [first, _] = named(tmp_path, ("first.c", text, {"kept"}), ("second.c", SECOND, set()))
    assert "kept_in_first" not in first and "walk_in_first" in first
    [remedy] = names.remedies
    assert remedy.startswith("second.c and first.c both have a function or an object named kept") and remedy.endswith("rename the static one")


OF_A_HEADER = "static int walk(int n)\n{\n    static const int days[1] = {1};\n    LOOP\n    return days[0] + n;\n}\n"


def test_a_function_that_only_loops_once_keeps_its_name_and_its_constants(tmp_path):
    text = OF_A_HEADER.replace("LOOP", "do { n--; } while (0);")
    names, written = named(tmp_path, ("first.c", text, set()), ("second.c", SECOND, set()))
    assert written[0] == text and not names.renamed and not names.remedies


def test_a_function_of_a_header_keeps_its_name_and_its_constants(tmp_path):
    texts = [read(tmp_path, name, OF_A_HEADER.replace("LOOP", "while (n > 0) n--;")) for name in ("first.h", "second.h")]
    in_units = [ReadText(Unit(f"{number}.c", one.unit.declarations), one.text) for number, one in enumerate(texts)]
    names = names_for_loops(in_units, read(tmp_path, "h.c", "int main(void) { return 0; }\n").unit)
    assert not names.renamed and not names.remedies and not any(names.wraps.values())


def test_names_of_one_file_stay(tmp_path):
    names, written = named(tmp_path, ("first.c", FIRST, {"kept"}), ("other.c", "int other(int n) { return n; }\n", set()))
    assert written[0] == FIRST and not names.renamed


ITS_OWN_NAME = {
    "sizeof": "sizeof(__func__)", "typeof": "sizeof(__typeof__(__FUNCTION__))", "value": "__PRETTY_FUNCTION__[0]",
}


@pytest.mark.parametrize("name", ITS_OWN_NAME)
def test_a_function_that_reads_its_own_name_keeps_it(tmp_path, name):
    text = FIRST.replace("return kept;", f"return kept + (int){ITS_OWN_NAME[name]};")
    names, [first, _] = named(tmp_path, ("first.c", text, set()), ("second.c", SECOND, set()))
    assert first == text and not names.renamed
    [remedy] = names.remedies
    assert remedy.startswith("second.c and first.c both have a function or an object named walk")


NOT_SHOWN = {"typeof": "__typeof__(kept) c = 3;", "an array size in a typeof": "__typeof__(int[sizeof(kept)]) d;", "a label": "int c(void) { goto kept; kept: return 1; }"}


@pytest.mark.parametrize("name", NOT_SHOWN)
def test_a_name_at_a_place_that_the_tree_does_not_show_stays(tmp_path, name):
    text = f"{FIRST}{NOT_SHOWN[name]}\n"
    names, [first, _] = named(tmp_path, ("first.c", text, {"kept"}), ("second.c", SECOND, set()))
    assert "kept_in_first" not in first and "walk_in_first" in first and len(names.remedies) == 1


OF_OTHERS = """struct kept { int kept; };
int of(int kept, struct kept *p);
int c(struct kept *p) { struct kept q = { .kept = 1 }; const char *t = "kept é kept"; return p->kept + p -> kept + q.kept + q . kept + t[0] + kept; }
"""


def test_the_same_word_for_a_member_a_tag_or_a_parameter_is_another_name(tmp_path):
    names, [first, _] = named(tmp_path, ("first.c", FIRST + OF_OTHERS, {"kept"}), ("second.c", SECOND, set()))
    assert not names.remedies and first.endswith(OF_OTHERS.replace("+ kept;", "+ kept_in_first;"))


def test_a_word_of_the_harness_is_no_new_name(tmp_path):
    reads = [read(tmp_path, "first.c", FIRST), read(tmp_path, "second.c", SECOND)]
    assert names_for_loops(reads, Unit("h.c", []), "int walk_in_first;").renamed == {"first.c": {"walk": "walk_in_first_2"}}


def test_a_text_is_told_in_the_names_of_the_code(tmp_path):
    names, _ = named(tmp_path, ("first.c", FIRST, {"kept"}), ("second.c", SECOND, set()))
    assert names.as_written("walk_in_first.overflow.1: kept_in_first$x in my_walk_in_first walk_in_first2()") == "walk.overflow.1: kept$x in my_walk_in_first walk_in_first2()"
    assert names.as_written("return_value_walk_in_first + a_return_value_walk_in_first") == "return_value_walk + a_return_value_walk_in_first"
    assert LoopNames().as_written("walk_in_first") == "walk_in_first"


def test_a_name_that_only_types_have_is_known(tmp_path):
    text = "typedef struct node { int len; } node;\ntypedef int num;\ntypedef long size;\nstruct list { int num; };\nint f(size n) { typedef short tiny; tiny size = 1; return size + n; }\n"
    names, _ = named(tmp_path, ("first.c", text, set()))
    assert names.names_of_types_only["first.c"] & {"node", "num", "size", "tiny", "len", "list"} == {"node", "tiny"}
