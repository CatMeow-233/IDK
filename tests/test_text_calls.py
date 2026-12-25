from __future__ import annotations

import re

import pytest
from check_agreement_support import checked_text
from library_model_support import run_tool, symbol_table
from record_layout_support import HARNESS, SOURCE_FILE, UNIT, layout_project

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.format_calls import CAST_THE_ARGUMENT, LITERAL_FORMAT, PLAIN_CONVERSIONS
from leanc.backends.cbmc.library_models import called_library_functions, refused_calls
from leanc.backends.cbmc.text_models import STRING_ENDS, TEXT_FITS
from leanc.foundation.models import StageResult
from leanc.foundation.status import Outcome
from leanc.rules.inserted_checks import CHECKED_VALUE, TEXT_BEYOND_THE_ARRAY, TEXT_WITHOUT_AN_END
from leanc.rules.library_models import TEXT_ENDS
from leanc.toolchain.tools import find_clang

pytestmark = pytest.mark.usefixtures("needs_clang")

DECLARATIONS = """typedef unsigned long size_t; typedef unsigned char byte;
int printf(const char *, ...); int sprintf(char *, const char *, ...); int snprintf(char *, size_t, const char *, ...); size_t strlen(const char *);
int atoi(const char *); long strtol(const char *, char **, int); int puts(const char *);
struct label8 { char text[8]; };
struct item { char name[8]; int used; byte raw[6]; char rows[3][4]; _Bool on; unsigned kind : 3; short few; struct label8 labels[3]; char last[]; };
struct ending { int id; char end[4]; }; struct hacked { int id; char hack[1]; }; enum color { RED, GREEN }; static char table[2][5], plain[9]; static int next(void) { return 1; }
"""
PARAMETERS = "struct item *p, struct ending *e, struct hacked *h, char *out, int k, char c, enum color color"
ROOM = {
    'sprintf(p->name, "x")': (8, "0"), 'snprintf(p->name, sizeof p->name, "x")': (8, "0"), 'sprintf((*p).name + p->used, "x")': (8, "0 + p->used"),
    'snprintf(&p->name[k], 3, "x")': (8, "0 + k"), 'sprintf(p->name + k - 1, "x")': (8, "0 + k - 1"),
    'sprintf(k + (p->name), "x")': (8, "0 + k"), 'sprintf((char *)p->raw, "x")': (6, "0"), 'sprintf((char *)p->raw + k, "x")': (6, "0 + k"),
    'sprintf((char *)&p->raw[k], "x")': (6, "0 + k"), 'sprintf(table[k], "x")': (5, "0"), 'sprintf(p->rows[k] + 1, "x")': (4, "0 + 1"),
    'sprintf((char *)p->rows, "x")': (12, "0"), 'sprintf(plain, "x")': None, 'sprintf(plain + k, "x")': None, 'sprintf(out, "x")': None,
    'sprintf((char *)&p->name, "x")': (8, "0"), 'sprintf((char *)&table[k], "x")': (5, "0"), 'sprintf(e->end, "x")': (4, "0"),
    'sprintf(h->hack, "x")': None, 'sprintf((*h).hack, "x")': None, 'sprintf(p->last, "x")': None, 'sprintf(&out[k], "x")': None, 'sprintf((char *)(p->rows + 1), "x")': None, 'sprintf((char *)p, "x")': None,
    'snprintf(p->name, strlen(out) + 1, "%s", out)': (8, "0"), 'sprintf((char *)&p->labels[k], "x")': None, 'sprintf((char *)p->labels, "x")': None,
    'sprintf(p->name + strlen(p->name), "x")': (8, "0 + strlen(p->name)"), 'sprintf(p->name + next(), "x")': (8, "0 + next()"),
    'sprintf(&p->name[p->used++], "x")': (8, "0 + p->used++"), 'sprintf(p->name + (k = 1), "x")': (8, "0 + (k = 1)"),
}
TEXTS_IN_AN_ARRAY = {
    "atoi(p->name)": ("p->name", "0, 8, ~0ul"), "strtol((char *)p->raw + k, &out, 10)": ("(char *)p->raw + (lean_c_step0 = (k))", "0 + lean_c_step0, 6, ~0ul"),
    "puts(p->name + p->used++)": ("p->name + (lean_c_step0 = (p->used++))", "0 + lean_c_step0, 8, ~0ul"), "atoi((k++, (const char *)p->raw))": ("(k++, (const char *)p->raw)", "0, 6, ~0ul"),
    "atoi(k ? p->name : e->end)": ("k ? (lean_c_length = 8, p->name) : (lean_c_length = 4, e->end)", "0, lean_c_length, ~0ul"),
    "atoi((k ? p->name + 1 : out) + c)": ("(k ? (lean_c_length = 8, p->name) + (lean_c_step0 = (1)) : out) + (lean_c_step1 = (c))", "0 + lean_c_step0 + lean_c_step1, lean_c_length, ~0ul"),
    "atoi(k ? p->name : &out[k])": ("k ? (lean_c_length = 8, p->name) : &(*({ &out[k]; }))", "0, lean_c_length, ~0ul"),
    "atoi(&(k ? p->name : e->end)[c])": ("&(*({ &(k ? (lean_c_length = 8, p->name) : (lean_c_length = 4, e->end))[(lean_c_step0 = (c))]; }))", "0 + lean_c_step0, lean_c_length, ~0ul"),
    "atoi(&*(p->name + k))": ("&*({ (p->name + (lean_c_step0 = (k))); })", "0 + lean_c_step0, 8, ~0ul"), "atoi(({ k++; p->name; }))": ("({ k++; p->name; })", "0, 8, ~0ul"),
    "atoi(({ k ? p->name : out; }))": ("({ k ? (lean_c_length = 8, p->name) : out; })", "0, lean_c_length, ~0ul"),
    "atoi(__builtin_choose_expr(1, &*p->name, out))": ("__builtin_choose_expr(1, &*(lean_c_length = 8, p->name), out)", "0, lean_c_length, ~0ul"),
    "atoi(p->name ?: out)": ("(lean_c_length = 8, p->name) ?: out", "0, lean_c_length, ~0ul"),
    'printf("%d%.3s", k, k ? p->name : out)': ("k ? (lean_c_length = 8, p->name) : out", "0, lean_c_length, 3ul"),
    'printf("%.s", p->name + k)': ("p->name + (lean_c_step0 = (k))", "0 + lean_c_step0, 8, 0ul"),
    'printf("%*.*s", 1, k, p->name + k)': ("p->name + (lean_c_step0 = (k))", "0 + lean_c_step0, 8, (lean_c_precision2 < 0 ? ~0ul : (unsigned long)lean_c_precision2)"),
    "atoi(plain)": None, "atoi(k ? plain : out)": None, "strtol(out, (char **)p->name, 10)": None, 'printf("%p", (void *)(k ? p->name : out))': None, "atoi((char *)(p->rows + k))": None,
}
_TEXT_RE = re.compile(rf"const char \*{CHECKED_VALUE} = \((?P<text>.*)\); __CPROVER_assert\({TEXT_ENDS}\({CHECKED_VALUE}, (?P<place>.*)\), \"")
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
    'printf("%s%s%s%s", out, plain, p->last, "x")': '"%s%s%s%s"', 'printf("%s", p->name + k)': '"%s"', 'printf("%s", (char *)p->labels)': '"%s"', 'printf(p->name, table[1])': "printf(p->name, ",
}
_INSERTED_RE = re.compile(
    rf"\(\{{ (?:long lean_c_step\d = 0; )*unsigned long lean_c_size = ~0ul; int {CHECKED_VALUE} = \((?P<call>.*)\); "
    r"long lean_c_place = (?P<place>[^;]*); .*?lean_c_place <= (?P<length>\d+)", re.S,
)
_STEP_RE = re.compile(r"\((lean_c_step\d) = \(((?:[^()]|\([^()]*\))*)\)\)")


def _checked(tmp_path, code: str) -> str:
    text = checked_text(tmp_path, f"{DECLARATIONS}int f({PARAMETERS}) {{ return {code}; }}\n", ()).text
    assert isinstance(text, str), text
    return text


@pytest.mark.parametrize("code", ROOM)
def test_a_text_is_checked_against_the_array_that_the_call_names(tmp_path, code):
    text = _checked(tmp_path, code)
    found = _INSERTED_RE.search(text)
    steps = dict(_STEP_RE.findall(found["call"])) if found else {}
    assert (None if found is None else (int(found["length"]), re.sub(r"lean_c_step\d", lambda step: steps[step[0]], found["place"]))) == ROOM[code]
    assert ("(lean_c_size = (" in text) == (code.startswith("snprintf") and ROOM[code] is not None)


@pytest.mark.parametrize("code", TEXTS_IN_AN_ARRAY)
def test_a_text_that_is_read_is_checked_against_the_array_that_the_call_names(tmp_path, code):
    text = _checked(tmp_path, code)
    found = _TEXT_RE.search(text)
    assert (found and found.group("text", "place")) == TEXTS_IN_AN_ARRAY[code], text
    assert ("({ int lean_c_precision2; printf(" in text) == ("(lean_c_precision2 = (((int)(k))))" in text) == ("%*.*s" in code)


@pytest.mark.parametrize("code", LENGTHS)
def test_a_format_tells_the_length_of_the_arrays_that_the_call_prints(tmp_path, code):
    text = _checked(tmp_path, code).partition("return")[2]
    assert LENGTHS[code] in text and ("lean_c_lengths" in text) == ("lean_c_lengths" in LENGTHS[code]), text


@pytest.mark.parametrize("code", PROMOTED)
def test_an_argument_gets_the_type_that_the_build_passes(tmp_path, code):
    text = _checked(tmp_path, code)
    assert re.findall(r"\(\((?:unsigned )?(?:int|long)\)\(.*?\)\)(?=[,)])", text.partition("return")[2]) == PROMOTED[code], text


def test_a_call_in_the_place_of_another_text_keeps_its_own_steps(tmp_path):
    text = _checked(tmp_path, 'sprintf(p->name + sprintf(p->name + k, "x"), "x")').partition("return")[2]
    assert text.index("(lean_c_step0 = (({ long lean_c_step0 = 0; ") < text.index("(lean_c_step0 = (k))") < text.index("long lean_c_place = 0 + lean_c_step0;")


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
struct w_line {{ char text[8]; int after; char tag[4]; int id; }};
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
    "many printed lines": "\n    ".join(
        f'printf("this is line {at:02} of the whole report about the table: %s has %u\\n", key, total);' for at in range(30)
    ) + "\n    return total;",
    "printed strings": 'printf("%s %u\\n", key, total);\n    fprintf(stderr, "%-4.2s", key + 1);\n    fputc(key[0], stdout);\n    putc(\'x\', stderr);\n    return total;',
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


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("name", WRONG)
def test_the_bounded_gate_finds_a_text_that_does_not_fit(tmp_path, name):
    body, failure = WRONG[name]
    result = _verified(tmp_path, body)
    assert result.outcome is Outcome.FAIL and {found.description for found in result.failures} == {failure}, result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("name", REFUSED)
def test_a_call_that_is_not_modelled_gives_neither_a_pass_nor_a_counterexample(tmp_path, name):
    body, remedy = REFUSED[name]
    result = _verified(tmp_path, body)
    assert result.outcome is Outcome.INCONCLUSIVE and result.failures == [], result.summary
    assert result.summary.endswith(remedy) and f"{SOURCE_FILE}:15" in result.summary
    assert (result.details["vacuity"] == {"status": "skipped", "probes": {}}) == body.startswith("snprintf")
