from __future__ import annotations

import re
from itertools import accumulate

import pytest
from check_agreement_support import checked_text
from library_model_support import run_tool, symbol_table
from record_layout_support import HARNESS, SOURCE_FILE, UNIT, layout_project

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.format_calls import CAST_THE_ARGUMENT, LITERAL_FORMAT, PLAIN_CONVERSIONS
from leanc.backends.cbmc.library_models import called_library_functions, refused_calls
from leanc.backends.cbmc.text_models import STRING_ENDS, TEXT_FITS
from leanc.backends.counterexample.properties import property_class
from leanc.foundation.models import StageResult
from leanc.foundation.status import Outcome
from leanc.rules.array_indexes import TWO_TYPES_OF_ONE_NAME, UNKNOWN_ELEMENTS
from leanc.rules.inserted_checks import OUTSIDE_THE_ARRAY, TEXT_BEYOND_THE_ARRAY, TEXT_WITHOUT_AN_END, size_in_bytes
from leanc.rules.library_models import TEXT_ENDS, TEXT_READERS
from leanc.toolchain.tools import find_clang

pytestmark = pytest.mark.usefixtures("needs_clang")

DECLARATIONS = """typedef unsigned long size_t; typedef unsigned char byte;
int printf(const char *, ...); int sprintf(char *, const char *, ...); int snprintf(char *, size_t, const char *, ...); size_t strlen(const char *);
int atoi(const char *); long strtol(const char *, char **, int); int puts(const char *);
struct label8 { char text[8]; }; typedef struct { char text[4]; } card; union word { char text[4]; int number; }; typedef char row_t[4]; typedef row_t grid_t[2]; typedef const row_t fixed_t;
struct item { char name[8]; int used; byte raw[6]; char rows[3][4]; _Bool on; unsigned kind : 3; __typeof__(char) hidden[4]; float shares[2]; struct { char text[4]; } cards[2]; short few; struct label8 labels[3]; card deck[2]; union word words[2]; row_t cells[2]; grid_t grid, grids[3]; fixed_t kept[2]; row_t single[1], one; int codes[3]; char last[]; };
struct ending { int id; char end[4]; }; struct hacked { int id; char hack[1]; }; struct rows { int id; row_t row[1]; }; struct empty { int id; char tail[0]; }; enum color { RED, GREEN }; static char table[2][5], plain[9]; static union { struct hacked item; struct empty none; char room[16]; } packed; static int next(void) { return 1; }
"""
PARAMETERS = "struct item *p, struct ending *e, struct hacked *h, struct rows *r, char *out, int k, char c, enum color color"
ROOM = {
    'sprintf(p->name, "x")': (8, "0"), 'snprintf(p->name, sizeof p->name, "x")': (8, "0"), 'sprintf((*p).name + p->used, "x")': (8, "0 + p->used"),
    'snprintf(&p->name[k], 3, "x")': (8, "0 + k"), 'sprintf(p->name + k - 1, "x")': (8, "0 + k - 1"),
    'sprintf(k + (p->name), "x")': (8, "0 + k"), 'sprintf((char *)p->raw, "x")': (6, "0"), 'sprintf((char *)p->raw + k, "x")': (6, "0 + k"),
    'sprintf((char *)&p->raw[k], "x")': (6, "0 + k"), 'sprintf(table[k], "x")': (5, "0"), 'sprintf(p->rows[k] + 1, "x")': (4, "0 + 1"),
    'sprintf((char *)p->rows, "x")': (12, "0"), 'sprintf(plain, "x")': None, 'sprintf(plain + k, "x")': None, 'sprintf(out, "x")': None,
    'sprintf((char *)&p->name, "x")': (8, "0"), 'sprintf((char *)&table[k], "x")': (5, "0"), 'sprintf(e->end, "x")': (4, "0"),
    'sprintf(h->hack, "x")': None, 'sprintf((*h).hack, "x")': None, 'sprintf(p->last, "x")': None, 'sprintf(&out[k], "x")': None, 'sprintf((char *)p, "x")': None,
    'sprintf((char *)(p->rows + k), "x")': (4, "0"), 'sprintf((char *)(p->rows + 1) + k, "x")': (4, "0 + k"), 'sprintf((char *)p->cells, "x")': (8, "0"), 'sprintf((char *)(k + p->cells), "x")': (4, "0"),
    'sprintf((char *)(&p->cells[0] + k), "x")': (4, "0"), 'sprintf((char *)p->cells + 4 * k, "x")': (8, "0 + 4 * k"), 'sprintf(p->cells[k] + 1, "x")': (4, "0 + 1"), 'sprintf((char *)p->grid, "x")': (8, "0"),
    'sprintf((char *)p->grids, "x")': (24, "0"), 'sprintf((char *)(p->grids + k), "x")': (8, "0"), 'sprintf(p->grids[k][1], "x")': (4, "0"), 'sprintf((char *)(p->kept + k), "x")': (4, "0"),
    'sprintf((char *)p->single, "x")': (4, "0"), 'sprintf((char *)(&p->name + k), "x")': (8, "0"), 'sprintf((char *)r->row, "x")': None, 'sprintf((char *)(r->row + k), "x")': (4, "0"), 'sprintf((char *)p->codes, "x")': (12, "0"), 'sprintf((char *)(p->codes + k), "x")': (12, "0 + 4 * k"),
    'sprintf((char *)&p->codes[k] - 1, "x")': (12, "0 + 4 * k - 1"), 'sprintf(((struct empty *)p)->tail, "x")': None, 'sprintf((char *)&p->few, "x")': (2, "0"),
    'sprintf(packed.item.hack, "x")': (1, "0"), 'sprintf(packed.none.tail, "x")': (0, "0"), 'sprintf((&packed.none)->tail, "x")': None,
    'sprintf((char *)((void *)p->name + k), "x")': (8, "0 + k"), 'sprintf(out = p->name, "x")': (8, "0"), 'sprintf(out = out + 1, "x")': None, 'snprintf(k ? out : p->name, 9, "x")': ("lean_c_length0", "0"),
    'snprintf(p->name, strlen(out) + 1, "%s", out)': (8, "0"),
    'sprintf(p->name + strlen(out), "x")': (8, "0 + strlen(out)"), 'sprintf(p->name + next(), "x")': (8, "0 + next()"),
    'sprintf(&p->name[p->used++], "x")': (8, "0 + p->used++"), 'sprintf(p->name + (k = 1), "x")': (8, "0 + (k = 1)"),
}
THE_WHOLE_TABLE = "(lean_c_array0 = (const char *)&(p->rows)[0], lean_c_size0 = 12ul, (char (*)[4])lean_c_array0)"
TEXTS_IN_AN_ARRAY = {
    "atoi(p->name)": ("p->name", "0", "8"), "strtol((char *)p->raw + k, &out, 10)": ("(char *)p->raw + (lean_c_step0 = (k))", "0 + lean_c_step0", "6"),
    "puts(p->name + p->used++)": ("p->name + (lean_c_step0 = (p->used++))", "0 + lean_c_step0", "8"), "atoi((k++, (const char *)p->raw))": ("(k++, (const char *)p->raw)", "0", "6"),
    "atoi(k ? p->name : e->end)": ("k ? (lean_c_length0 = 8, p->name) : (lean_c_length0 = 4, e->end)", "0", "lean_c_length0"),
    "atoi((k ? p->name + 1 : out) + c)": ("(k ? (lean_c_length0 = 8, p->name) + (lean_c_step0 = (1)) : out) + (lean_c_step1 = (c))", "0 + lean_c_step0 + lean_c_step1", "lean_c_length0"),
    "atoi(k ? p->name : &out[k])": ("k ? (lean_c_length0 = 8, p->name) : &(*({ &out[k]; }))", "0", "lean_c_length0"),
    "atoi(&(k ? p->name : e->end)[c])": ("&(*({ &(k ? (lean_c_length0 = 8, p->name) : (lean_c_length0 = 4, e->end))[(lean_c_step0 = (c))]; }))", "0 + lean_c_step0", "lean_c_length0"),
    "atoi(&*(p->name + k))": ("&*({ (p->name + (lean_c_step0 = (k))); })", "0 + lean_c_step0", "8"), "atoi(({ k++; p->name; }))": ("({ k++; p->name; })", "0", "8"),
    "atoi(({ if (c) goto end; k++; end: p->name; }))": ("({ if (c) goto end; k++; end: p->name; })", "0", "8"), "atoi(({ __attribute__((nomerge)) (next(), p->name); }))": ("({ __attribute__((nomerge)) (next(), ((char *)(p->name))); })", "0", "8"),
    "atoi(({ k ? p->name : out; }))": ("({ k ? (lean_c_length0 = 8, p->name) : out; })", "0", "lean_c_length0"), "atoi(__extension__ (p->name + k))": ("__extension__ (p->name + (lean_c_step0 = (k)))", "0 + lean_c_step0", "8"),
    "atoi(__extension__ p->name)": ("__extension__ p->name", "0", "8"),
    "atoi(__builtin_choose_expr(1, &*p->name, out))": ("__builtin_choose_expr(1, &*(lean_c_length0 = 8, p->name), out)", "0", "lean_c_length0"),
    "atoi(p->name ?: out)": ("(lean_c_length0 = 8, p->name) ?: out", "0", "lean_c_length0"), "atoi((char *)(&p->rows[0] + k))": (f"((const char *)(lean_c_place0 = (const char *)((char *)(&({THE_WHOLE_TABLE} + 0)[0] + k))))", "0", "4"),
    'printf("%d%.3s", k, k ? p->name : out)': ("k ? (lean_c_length0 = 8, p->name) : out", "0", "lean_c_length0", "3ul"),
    'printf("%.s", p->name + k)': ("p->name + (lean_c_step0 = (k))", "0 + lean_c_step0", "8", "0ul"),
    'printf("%*.*s", 1, k, p->name + k)': ("p->name + (lean_c_step0 = (k))", "0 + lean_c_step0", "8", "(lean_c_precision0 < 0 ? ~0ul : (unsigned long)lean_c_precision0)"),
    'printf("%s", (char *)((card *)p->name + 1))': (f"(char *)((card *)p->name + (lean_c_element0 = {size_in_bytes('*((card *)p->name + 1)')}, (lean_c_step0 = (1))))", "0 + lean_c_element0 * lean_c_step0", "8"),
    'printf("%s", (void *)(k ? p->name : out))': ("(void *)(k ? (lean_c_length0 = 8, p->name) : out)", "0", "lean_c_length0"),
    "atoi(plain)": None, "atoi(k ? plain : out)": None, "strtol(out, (char **)p->name, 10)": None, 'printf("%p", (void *)(k ? p->name : out))': None, 'printf("%s", k ? p->codes : &k)': None,
    'printf("%s", &p->on + k)': None, 'printf("%.*s", 1.5, p->name + k)': None, 'printf("%.*s", 1L, p->name + k)': None, "atoi((char *)&k)": None, "atoi((char *)(e + k))": None, "atoi((char *)&((card *)out)[k])": None,
}
TEXTS_IN_STRUCTS = {
    'sprintf((char *)(p->labels + k), "x")': ("p->labels", "*(p->labels + k)"), "atoi((char *)&p->labels[k])": ("p->labels", "*(&p->labels[k])"),
    'printf("%s", (char *)p->labels)': ("p->labels", None), "atoi((char *)&p->labels)": ("p->labels", None), "atoi((char *)&p->cards[1])": ("p->cards", "*(&p->cards[1])"), "atoi((char *)p->hidden)": ("p->hidden", None),
    "atoi((char *)&p->shares)": ("p->shares", None), "atoi((char *)&p->deck[k])": ("p->deck", "*(&p->deck[k])"), "puts((char *)(p->words + k))": ("p->words", "*(p->words + k)"),
    'printf("%s", (char *)&p->labels[1])': ("p->labels", "*(&p->labels[1])"),
}
REFUSED_TEXTS = {
    "atoi((char *)&p->hidden[k])": "&p->hidden[k]", 'sprintf((char *)(p->shares + 1), "x")': "p->shares + 1",
    'printf("%s", (__typeof__(c) *)p->name + k)': "(__typeof__(c) *)p->name + k", 'printf("%s", p->hidden)': "p->hidden",
}
NUMBER_TYPES = {"l": "long", "ll": "long long", "ul": "unsigned long", "ull": "unsigned long long"}
TYPES_OF_THE_READERS = {
    **{name: (result_type, "const char *", "p->name") for name, result_type in (("puts", "int"), ("atoi", "int"), ("atol", "long"), ("atoll", "long long"))},
    **{f"{prefix}strto{end}": (name, "const char *, char **, int", "p->name, 0, 10") for end, name in NUMBER_TYPES.items() for prefix in ("", "__isoc23_")},
    "fputs": ("int", "const char *, void *", "p->name, 0"),
}
CALLS_WITHOUT_A_CHECK = (
    "int atoi(const char *); extern struct item { char name[8]; } one; int kept = __builtin_choose_expr(1, 3, atoi(one.name));\n",
    "int atoi(void); int f(void) { return atoi(); }\n", "int printf(void); int f(void) { return printf(); }\n",
    "int snprintf(char *, unsigned long); int f(char *s) { return snprintf(s, 1); }\n", "long strtol(const char *); long f(const char *s) { return strtol(s); }\n",
)
PROMOTED = {
    'snprintf(out, 9, "%d", c)': ["((int)(c))"], 'sprintf(out, "%d%d", p->on, p->few)': ["((int)(p->on))", "((int)(p->few))"],
    'sprintf(out, "%u", color)': ["((unsigned int)(color))"], 'sprintf(out, "%u", p->kind)': ["((int)(p->kind))"], 'sprintf(out, "%d", k < 1)': ["((int)(k < 1))"],
    'sprintf(out, "%ld%s%c", 1L, out, 97)': ["((long)(1L))", "((int)(97))"], 'sprintf(out, "%s", out)': [],
    'printf("%.*s%f", p->on, out, 1.5f)': ["((int)(p->on))"],
}
LENGTHS = {
    'printf("%s %d\\n" "%s", p->name, k, table[k])': '"%s %d\\n" "%s" "\\0" "lean_c_lengths:0=8,2=5"',
    'sprintf(out, ("%s%s"), out, (const char *)p->raw)': '("%s%s" "\\0" "lean_c_lengths:1=6")',
    'snprintf(out, 9, "%.*s", k, (*p).rows[1])': '"%.*s" "\\0" "lean_c_lengths:1=4"',
    'printf("%s%s%s%s", &p->name[0], table[1] + 2, p->name + 3 - 1, p->name + 9)': '"%s%s%s%s" "\\0" "lean_c_lengths:0=8,1=3,2=6"',
    'printf("%s%s%s%s", out, plain, p->last, "x")': '"%s%s%s%s"', 'printf("%s", p->name + k)': '"%s"', 'printf(p->name, table[1])': "printf(({ p->name; }), ", 'printf(p->name, out)': "printf(p->name, out)",
    'printf(__extension__ "%s", p->name)': '__extension__ "%s" "\\0" "lean_c_lengths:0=8"', 'printf(__builtin_choose_expr(1, "%s", "%d"), p->name)': '({ __builtin_choose_expr(1, (&*("%s")), (&*("%d"))); })',
    'printf("%s", (__typeof__(c) *)p->name)': '"%s" "\\0" "lean_c_lengths:0=8"',
    'printf("%s%s%s", (char *)p->cells, (char *)(p->cells + k), (char *)(p->cells + k) + 1)': '"%s%s%s" "\\0" "lean_c_lengths:0=8,1=4,2=3"', 'printf("%s", p->codes)': '"%s" "\\0" "lean_c_lengths:0=12"', 'printf("%s", (char *)(p->codes + 1))': '"%s" "\\0" "lean_c_lengths:0=8"',
}
ROWS = {
    "puts(p->rows[k])": "3", "atoi(k ? p->rows[2 * k] : out)": "3", 'snprintf(table[k], 5, "x")': "2", "atoi((char *)(&p->cells[k]))": "2", 'printf("%s", p->rows[k] + 1)': "3",
    "puts((char *)(&p->name + k))": "1", 'printf("%s", (&p->cards[1].text)[k])': "1", 'snprintf(*(k + &p->one), 4, "x")': "1", "atoi((char *)&*(&p->cells[k]))": "2", "atoi((char *)(p->rows + k))": "3", "puts(*(k + p->rows) + 1)": "3",
    "strlen(p->rows[k])": "3", 'printf("%.1s", p->rows[k])': "3", 'printf("%p", p->rows[k])': None, "atoi(&p->name[k])": None,
    'printf("%.0s", p->rows[k])': None, 'printf("%.*s", k, p->rows[k])': None, 'snprintf(p->rows[k], k, "x")': None,
}
_NAME_RE = re.compile(r"(lean_c_[a-z]+)\d+(?:_\d+)?")
_ROOM_RE = re.compile(r"__CPROVER_assert\((?P<length>\w+) < 0 \|\| \(\((?P<place>[^&]*)\) >= 0 && ")


def _checked(tmp_path, code: str) -> str:
    text = checked_text(tmp_path, f"{DECLARATIONS}int f({PARAMETERS}) {{ return {code}; }}\n", ()).text
    assert isinstance(text, str), text
    return text


def _with_short_names(text: str) -> str:
    names: dict[str, str] = {}
    for name in _NAME_RE.finditer(text):
        names.setdefault(name[0], f"{name[1]}{sum(short.startswith(name[1]) for short in names.values())}")
    return _NAME_RE.sub(lambda name: names[name[0]], text)


def _kept(text: str, name: str) -> str:
    start = text.index(f"{name} = (") + len(f"{name} = (")
    depths = accumulate((char == "(") - (char == ")") for char in text[start:])
    return text[start : start + next(at for at, depth in enumerate(depths) if depth < 0)]


@pytest.mark.parametrize("code", ROOM)
def test_a_text_is_checked_against_the_array_that_the_call_names(tmp_path, code):
    text = _with_short_names(_checked(tmp_path, code))
    found = _ROOM_RE.search(text)
    length, place = found.group("length", "place") if found else (None, "")
    place = re.sub(r"lean_c_step\d", lambda step: _kept(text, step[0]), place)
    assert (None if found is None else (int(length) if length.isdigit() else length, place)) == ROOM[code]
    assert ("(lean_c_size0 = (" in text) == (code.startswith("snprintf") and ROOM[code] is not None)


@pytest.mark.parametrize("code", TEXTS_IN_AN_ARRAY)
def test_a_text_that_is_read_is_checked_against_the_array_that_the_call_names(tmp_path, code):
    text = _with_short_names(_checked(tmp_path, code))
    if TEXTS_IN_AN_ARRAY[code] is None:
        assert "lean_c_result0" not in text
        return
    kept, place, length, *most = TEXTS_IN_AN_ARRAY[code]
    assert _kept(text, "lean_c_text0") == kept and code.partition("(")[0] in _kept(text, "lean_c_result0")
    judged = f'__CPROVER_assert({TEXT_ENDS}(lean_c_text0, ({place}), {length}, {[*most, "~0ul"][0]}), "{TEXT_WITHOUT_AN_END} `'
    assert judged in text and text.partition(judged)[2].partition(" names")[2].startswith('"), lean_c_result0); })')
    assert ("(lean_c_precision0 = (((int)(k))))" in text) == ("%*.*s" in code)
    assert ("lean_c_length0 = -1, " in text) == (length == "lean_c_length0") and ("lean_c_step0 = 0, " in text) == ("step0" in place)


@pytest.mark.parametrize("name", TYPES_OF_THE_READERS)
def test_every_function_that_reads_a_text_is_checked(tmp_path, name):
    result_type, parameters, arguments = TYPES_OF_THE_READERS[name]
    unit = f"{result_type} {name}({parameters}); struct item {{ char name[8]; }}; void f(struct item *p) {{ (void){name}({arguments}); }}\n"
    text = checked_text(tmp_path, unit, ()).text
    assert isinstance(text, str) and f"({{ {result_type} lean_c_result0; " in (short := _with_short_names(text)), text
    assert f"{TEXT_ENDS}(lean_c_text0, (0), 8, ~0ul)" in short


def test_the_list_of_the_functions_that_read_a_text_is_complete():
    assert TYPES_OF_THE_READERS.keys() == TEXT_READERS


@pytest.mark.parametrize("unit", CALLS_WITHOUT_A_CHECK)
def test_a_call_outside_every_function_or_with_too_few_arguments_gets_no_check(tmp_path, unit):
    assert checked_text(tmp_path, unit, ()).text == unit


@pytest.mark.parametrize(("text", "is_refused"), [("p->name", False), ("p->plain", False), ("(char *)(p->name + 1)", True)])
def test_an_array_whose_elements_have_one_of_two_types_is_refused(tmp_path, text, is_refused):
    first = "int puts(const char *); typedef char cell[4]; struct item { cell name[2]; char plain[4]; }; "
    problem = checked_text(tmp_path, f"{first}void f(struct item *p) {{ typedef char cell[8]; puts({text}); }}\n", ()).text
    assert isinstance(problem, str) != is_refused and (not is_refused or TWO_TYPES_OF_ONE_NAME.format(code="p->name + 1") in problem.summary)


@pytest.mark.parametrize("code", REFUSED_TEXTS)
def test_a_text_in_an_array_whose_size_lean_c_cannot_tell_is_refused(tmp_path, code):
    problem = checked_text(tmp_path, f"{DECLARATIONS}int f({PARAMETERS}) {{ return {code}; }}\n", ()).text
    assert not isinstance(problem, str) and UNKNOWN_ELEMENTS.format(code=REFUSED_TEXTS[code]) in problem.summary, problem


@pytest.mark.parametrize("code", TEXTS_IN_STRUCTS)
def test_a_text_in_elements_of_another_type_is_checked_against_their_size_in_the_program(tmp_path, code):
    array, element = TEXTS_IN_STRUCTS[code]
    text = _with_short_names(_checked(tmp_path, code))
    assert f"(lean_c_length0 = {size_in_bytes(array)}, " in text and re.search(r", lean_c_length0, ~0ul\)|\(lean_c_length0 < 0 \|\|", text), text
    assert ("lean_c_element0" in text) == (element is not None)
    assert element is None or (f"(lean_c_element0 = {size_in_bytes(element)}, (lean_c_step0 = (" in text and "(0 + lean_c_element0 * lean_c_step0)" in text), text


@pytest.mark.parametrize("code", ROWS)
def test_the_row_of_a_text_is_a_row_of_the_table(tmp_path, code):
    text = _checked(tmp_path, code)
    below, at_most = (re.search(rf"\) {less} (\d) *, \"{re.escape(OUTSIDE_THE_ARRAY)}", text) for less in ("<", "<="))
    assert (below and below[1]) == ROWS[code] and (at_most is None) == (ROWS[code] is not None), text


def test_an_index_behind_the_address_of_a_member_is_no_row_where_no_text_is_named(tmp_path):
    assert OUTSIDE_THE_ARRAY not in _checked(tmp_path, "(&p->used)[k] + (&p->name)[k][1]")


def test_a_failed_check_shows_the_text_that_the_call_names(tmp_path):
    text = _checked(tmp_path, """atoi(k ? p->name : "a\\"")""")
    assert f'"{TEXT_WITHOUT_AN_END} `k ? p->name : \\"a\\\\\\"\\"` names"' in text, text
    for failure, kind in ((TEXT_WITHOUT_AN_END, "precondition_instance"), (TEXT_BEYOND_THE_ARRAY, "array_bounds")):
        assert property_class("f.assertion.1", f"{failure} `p->name in p->list` names") == kind


def test_a_compound_literal_of_a_checked_call_lives_as_long_as_in_the_program(tmp_path):
    text = _with_short_names(_checked(tmp_path, "atoi(k ? p->name : (out = (char[]){0}))"))
    assert "{ int lean_c_result0; const char *lean_c_text0; long lean_c_length0; " in text and "({" not in text.partition("int f(")[2]
    assert "return (lean_c_text0 = 0, lean_c_length0 = -1, lean_c_result0 = (atoi(" in text and "), lean_c_result0); }" in text
    in_a_loop = _with_short_names(_checked(tmp_path, "({ while (k--) { atoi(k ? p->name : (out = (char[]){0})); } 0; })"))
    assert "({ while (k--) { int lean_c_result0; " in in_a_loop
    without_a_blank = _with_short_names(_checked(tmp_path, "({ while (k--) {atoi(k ? p->name : (out = (char[]){0}));} 0; })"))
    assert "({ while (k--) { int lean_c_result0; " in without_a_blank and ";(lean_c_text0 = 0, " in without_a_blank


def test_a_function_of_a_header_is_changed_alike_in_every_unit(tmp_path):
    first, second = (checked_text(tmp_path, f"{before}{DECLARATIONS}int f({PARAMETERS}) {{ return atoi(p->name + k); }}\n", ()).text for before in ("", "int one;\n"))
    assert "lean_c_result" in first and second == f"int one;\n{first}"


@pytest.mark.parametrize("code", LENGTHS)
def test_a_format_tells_the_length_of_the_arrays_that_the_call_prints(tmp_path, code):
    text = _checked(tmp_path, code).partition("return")[2]
    assert LENGTHS[code] in text and ("lean_c_lengths" in text) == ("lean_c_lengths" in LENGTHS[code]), text


@pytest.mark.parametrize("code", PROMOTED)
def test_an_argument_gets_the_type_that_the_build_passes(tmp_path, code):
    text = _checked(tmp_path, code)
    assert re.findall(r"\(\((?:unsigned )?(?:int|long)\)\(.*?\)\)(?=[,)])", text.partition("return")[2]) == PROMOTED[code], text


def test_a_call_in_the_place_of_another_text_keeps_its_own_steps(tmp_path):
    text = _with_short_names(_checked(tmp_path, 'sprintf(p->name + sprintf(p->name + k, "x"), "x")')).partition("return")[2]
    assert _kept(text, "lean_c_step0").startswith("({ int lean_c_result1; long lean_c_step1; ") and _kept(text, "lean_c_step1") == "k"
    assert "(0 + lean_c_step0)" in text.partition("lean_c_result1); })")[2]


VALUES = {
    "int": "7", "unsigned": "7", "char": "'x'", "short": "7", "_Bool": "1", "enum color": "GREEN", "long": "7", "size_t": "7", "float": "1.5f", "double": "1.5",
    "long double": "1.5", "char *": '"text"', "const byte *": '(const byte *)"text"', "const void *": '"text"', "int *": "(int *)0", "struct pair": "{1, 2}",
    "struct big": "{1, 2, 3}",
}
CONVERSIONS = ("%d", "%hhd", "%hu", "%ld", "%llx", "%jd", "%zu", "%td", "%c", "%lc", "%f", "%.2e", "%lg", "%Lf", "%s", "%5.3s", "%p", "%*d", "%.*f")
PRINTED = [(conversion, name) for conversion in CONVERSIONS for name in VALUES]
FITTING = 6 * 6 + 5 * 2 + 4 * 2 + 1 + 2 * 3 + 4
CALLED_WITH = """typedef unsigned long size_t; typedef unsigned char byte; enum color { RED, GREEN }; struct pair { int a, b; }; struct big { long a, b, c; };
int printf(const char *, ...);
int main(void)
{
"""


def _program_that_prints(printed: list[tuple[str, str]]) -> str:
    values = "".join(f"    {name} v{at} = {value};\n" for at, (name, value) in enumerate(VALUES.items()))
    names = list(VALUES)
    calls = "".join(f'    printf("{text}|%s\\n", {"3, " if "*" in text else ""}v{names.index(name)}, "end");\n' for text, name in printed)
    return f'# 1 "{UNIT}"\n{CALLED_WITH}{values}{calls}    return 0;\n}}\n'


@pytest.mark.usefixtures("needs_cbmc")
def test_an_argument_is_admitted_where_the_c_library_finds_it_and_refused_where_clang_warns(tmp_path):
    first = CALLED_WITH.count("\n") + len(VALUES) + 1
    text = checked_text(tmp_path, _program_that_prints(PRINTED), ()).text
    (tmp_path / UNIT).write_text(text)
    table = symbol_table(tmp_path, UNIT)
    refused = {call.location.line - first for call in refused_calls(table, called_library_functions([table])[0])}
    (tmp_path / UNIT).write_text(_program_that_prints(PRINTED))
    warnings = run_tool([str(find_clang()), "-fsyntax-only", "-Wno-everything", "-Wformat", "-fno-caret-diagnostics", UNIT], tmp_path).stderr
    assert refused <= {int(line) - first for line in re.findall(rf"^{UNIT}:(\d+):", warnings, re.M)}
    admitted = [pair for at, pair in enumerate(PRINTED) if at not in refused]
    (tmp_path / UNIT).write_text(_program_that_prints(admitted))
    assert run_tool([str(find_clang()), "-w", UNIT, "-o", "printing"], tmp_path).returncode == 0
    assert run_tool(["./printing"], tmp_path).stdout.count("|end\n") == len(admitted) == FITTING


SOURCE = """#include "w.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef char cell[4];
struct w_line {{ char text[8]; int after; char tag[4]; int id; cell cells[2]; char last[4]; }};
static int w_filled(char *tag, unsigned count)
{{
    memset(tag, '1', 4);
    if (count < 4) {{
        tag[count] = 0;
    }}
    return 10;
}}
unsigned w_tally(const unsigned char *table, size_t count)
{{
    struct w_line line = {{"", 7, "", 7}};
    char out[12], key[3] = {{0}};
    unsigned total = 0;
    for (size_t i = 0; i < count && i < 4; i++) {{
        total += table[i];
    }}
    key[0] = (char)table[0];
    {body}
}}
"""
LINE_OF_THE_BODY = SOURCE.partition("{body}")[0].count("\n") + 1
HONEST = {
    "hexadecimal bytes": 'sprintf(out, "%02x%02x", table[0], table[1]);\n    return out[4] == 0 && out[1] == "0123456789abcdef"[table[0] & 15] ? total : 9999;',
    "a member as long as the text": 'sprintf(line.text, "%d", (int)total);\n    return line.after == 7 && strlen(line.text) >= 1 ? total : 9999;',
    "a text that is cut": 'int n = snprintf(line.text, sizeof line.text, "%s: %u bytes", key, total);\n    return n >= 9 && line.text[6] != 0 && line.text[7] == 0 && line.after == 7 ? total : 9999;',
    "two texts one after the other": 'size_t at = 0;\n    at += (size_t)snprintf(out + at, sizeof out - at, "%s=", key);\n'
    '    at += (size_t)snprintf(out + at, sizeof out - at, "%u;", total);\n    return at >= 3 && out[at] == 0 && out[at - 1] == \';\' ? total : 9999;',
    "a member printed as far as it goes": 'memset(line.tag, \'x\', sizeof line.tag);\n    printf("%.4s", line.tag);\n    line.tag[3] = 0;\n'
    '    printf("%s and %s\\n", line.tag, key);\n    printf("%s and %s\\n", key, line.tag);\n    printf("%s and %s\\n", key, "text");\n    return total;',
    "a text behind the text of a member": 'sprintf(line.text, "%u", total % 1000);\n'
    '    snprintf(line.text + strlen(line.text), sizeof line.text - strlen(line.text), "%s|", key);\n'
    "    return line.after == 7 && line.text[strlen(line.text) - 1] == '|' ? total : 9999;",
    "a text behind the text that the same call writes": 'sprintf(line.text + sprintf(line.text, "%u:", total), "%.2s", "long");\n'
    '    return line.after == 7 && strcmp(strchr(line.text, \':\'), ":lo") == 0 ? total : 9999;',
    "a text in one of two members": 'const char *name = total % 2 ? "abcd" : "ab";\n    snprintf(total % 2 ? line.text : line.tag, total % 2 ? sizeof line.text : sizeof line.tag, "%s", name);\n'
    '    printf("%s|%.3s", total % 2 ? line.text : line.tag, total % 2 ? line.tag : line.text);\n    return line.after == 7 && line.id == 7 ? total : 9999;',
    "a text behind a place in a member": 'sprintf(line.text, "%u %u", total % 100, total % 7);\n    size_t at = strlen(line.text) - 1;\n'
    '    printf("%s", line.text + at);\n    puts(&line.text[at]);\n    return (unsigned)atoi(line.text + at) == total % 7 && strtol(line.text, NULL, 10) == (long)(total % 100) ? total : 9999;',
    "a precision that ends the text of a member": 'memset(line.tag, \'x\', sizeof line.tag);\n    printf("%.*s", (int)(4 - total % 4), line.tag + total % 4);\n    return total;',
    "a text of a row": 'sprintf(line.cells[total % 2], "%u", total % 1000);\n    puts((const char *)(line.cells + total % 2));\n'
    '    printf("%s%s", (const char *)line.cells, (const char *)(line.cells + total % 2));\n    return (unsigned)atoi((const char *)(line.cells + total % 2)) == total % 1000 ? total : 9999;',
    "a text in a row": 'snprintf((char *)(line.cells + total % 2), sizeof(cell), "%u", total);\n    return line.after == 7 && line.last[0] == 0 && line.cells[total % 2][3] == 0 ? total : 9999;',
    "a text that a later argument ends": 'memset(line.tag, \'1\', sizeof line.tag);\n    line.id = 0;\n    return strtol(line.tag, NULL, w_filled(line.tag, total % 4)) <= 111 ? total : 9999;',
    "a compound literal as a text": 'puts(total % 2 ? line.text : (char[]){\'#\', 0});\n    return atoi((struct w_line){{(char)(\'0\' + total % 10)}, 1, "", 2, {""}, ""}.text) == (int)(total % 10) ? total : 9999;',
    "compound literals in a loop": 'const char *kept = "";\n    for (unsigned i = 0; i < 2; i++) {\n'
    '        snprintf(line.text, sizeof line.text, "%s", (kept = (char[]){(char)(\'a\' + i), 0}));\n        puts(i ? (char[]){\'x\', 0} : line.tag + i);\n'
    '        total += kept[0] - \'a\' - i;\n    }\n    return line.text[0] == \'b\' ? total : 9999;',
    "a text in a member or in another array": 'snprintf(total % 2 ? out : line.tag, total % 2 ? sizeof out : sizeof line.tag, "%u", 1000 + total);\n    return total % 2 == 0 || strlen(out) == 4 ? total : 9999;',
    "many printed lines": "\n    ".join(
        f'printf("this is line {at:02} of the whole report about the table: %s has %u\\n", key, total);' for at in range(30)
    ) + "\n    return total;",
    "printed strings": 'printf("%s %u\\n", key, total);\n    fprintf(stderr, "%-4.2s", key + 1);\n    fputc(key[0], stdout);\n    putc(\'x\', stderr);\n    return total;',
}
ASSERTED_BEHIND_THE_CALL = {
    "a text in one of two members", "a text behind a place in a member", "a precision that ends the text of a member", "a text of a row", "a text that a later argument ends",
    "a compound literal as a text", "compound literals in a loop",
}
WRONG = {
    "a member that is too short": ('snprintf(line.text, sizeof line, "%u bytes", total);\n    return total;', TEXT_BEYOND_THE_ARRAY),
    "a place in front of a member": ('snprintf(line.tag - 4, 4, "%u", total % 1000);\n    return total;', TEXT_BEYOND_THE_ARRAY),
    "a size one larger than the member": ('snprintf(line.text, sizeof line.text + 1, "%08u", total);\n    return total;', TEXT_BEYOND_THE_ARRAY),
    "the whole size behind the text of a member": (
        'sprintf(line.text, "%04u", total);\n    snprintf(line.text + strlen(line.text), sizeof line.text, "%04u", total);\n    return total;',
        TEXT_BEYOND_THE_ARRAY,
    ),
    "a local array that is too short": ('sprintf(out, "%u bytes in all", total);\n    return total;', TEXT_FITS),
    "a signed character": ('sprintf(out, "%02x%02x", (signed char)table[0], (signed char)table[1]);\n    return total;', TEXT_FITS),
    "a member without an end": (
        'memset(line.tag, \'x\', sizeof line.tag);\n    printf("%s and %.4s\\n", key, line.tag);\n    printf("%s and %s\\n", key, line.tag);\n'
        "    return total;", STRING_ENDS,
    ),
    "a text from a member without an end": (
        'memset(line.tag, \'x\', sizeof line.tag);\n    line.id = 0;\n    snprintf(out, sizeof out, "%s", line.tag);\n    return total;', STRING_ENDS,
    ),
    "a member without an end behind its first byte": (
        'memset(line.tag, \'x\', sizeof line.tag);\n    line.id = 0;\n    printf("%s\\n", &line.tag[0]);\n    printf("%s\\n", line.tag + 1);\n    return total;',
        STRING_ENDS,
    ),
    "a text in the shorter of two members": (
        'snprintf(total % 2 ? line.text : line.tag, sizeof line.text, "%u!!!", total);\n    return total;', TEXT_BEYOND_THE_ARRAY,
    ),
    "a text from one of two members": (
        'memset(line.tag, \'x\', sizeof line.tag);\n    line.id = 0;\n    snprintf(out, sizeof out, "%s", total % 2 ? line.text : line.tag);\n    return total;',
        TEXT_WITHOUT_AN_END,
    ),
    "a number from a member without an end": (
        'memset(line.tag, \'1\', sizeof line.tag);\n    line.id = 0;\n    return atoi(line.tag) > 0 ? total : 9999;', TEXT_WITHOUT_AN_END,
    ),
    "a number behind the first digit of a member without an end": (
        'memset(line.tag, \'1\', sizeof line.tag);\n    line.id = 0;\n    return strtoul(&line.tag[total % 4], NULL, 10) > 0 ? total : 9999;', TEXT_WITHOUT_AN_END,
    ),
    "a line from a member without an end": ('memset(line.tag, \'x\', sizeof line.tag);\n    line.id = 0;\n    puts(line.tag);\n    return total;', TEXT_WITHOUT_AN_END),
    "a precision beyond the member": (
        'memset(line.tag, \'x\', sizeof line.tag);\n    line.id = 0;\n    printf("%.*s", 4, line.tag + total % 4);\n    return total;', TEXT_WITHOUT_AN_END,
    ),
    "a number that a later argument fills": ('line.id = 0;\n    return strtol(line.tag, NULL, w_filled(line.tag, total % 5)) >= 0 ? total : 9999;', TEXT_WITHOUT_AN_END),
    "a printed text that a later argument fills": (
        'line.id = 0;\n    printf("%s:%d", line.tag + total % 2, w_filled(line.tag, total % 5));\n    return total;', TEXT_WITHOUT_AN_END,
    ),
    "a number of a row without an end": (
        'w_filled(line.cells[0], total % 5);\n    return atoi((const char *)(line.cells + total % 2)) >= 0 ? total : 9999;', TEXT_WITHOUT_AN_END,
    ),
    "a text beyond its row": ('snprintf((char *)(line.cells + total % 1), sizeof line.cells, "%u", 1000 + total);\n    return total;', TEXT_BEYOND_THE_ARRAY),
    "a key without an end": ('memset(key, \'x\', sizeof key);\n    printf("%s\\n", key);\n    return total;', STRING_ENDS),
}
REFUSED = {
    "a floating-point text": ('snprintf(out, sizeof out, "%.1f", 1.5);\n    return out[1] == \'.\' ? total : 9999;', PLAIN_CONVERSIONS),
    "a double for an integer": ('printf("%d %s\\n", 1.5, key);\n    return total;', CAST_THE_ARGUMENT),
    "a chosen format": ('snprintf(out, sizeof out, count ? "%d" : "%u", 1);\n    return out[0] == \'1\' ? total : 9999;', LITERAL_FORMAT),
}


def _verified(tmp_path, body: str) -> StageResult:
    harness = HARNESS.replace("table, count)", "table, count % 2 + 1)")
    return run_cbmc(layout_project(tmp_path, source=SOURCE.format(body=body), harness=harness))


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("name", HONEST)
def test_the_bounded_gate_knows_what_a_text_function_writes(tmp_path, name):
    result = _verified(tmp_path, HONEST[name])
    assert result.outcome is Outcome.PASS, result.summary
    assert not any(TEXT_ENDS in line for line in result.details["assumptions"])
    assert (TEXT_ENDS in result.details["library_models"]["own"]) == (name in ASSERTED_BEHIND_THE_CALL)


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("name", WRONG)
def test_the_bounded_gate_finds_a_text_that_does_not_fit(tmp_path, name):
    body, failure = WRONG[name]
    result = _verified(tmp_path, body)
    assert result.outcome is Outcome.FAIL and all(found.description.startswith(failure) for found in result.failures), result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("name", REFUSED)
def test_a_call_that_is_not_modelled_gives_neither_a_pass_nor_a_counterexample(tmp_path, name):
    body, remedy = REFUSED[name]
    result = _verified(tmp_path, body)
    assert result.outcome is Outcome.INCONCLUSIVE and result.failures == [], result.summary
    assert result.summary.endswith(remedy) and f"{SOURCE_FILE}:{LINE_OF_THE_BODY}" in result.summary
    assert (result.details["vacuity"] == {"status": "skipped", "probes": {}}) == body.startswith("snprintf")
