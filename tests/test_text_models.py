from __future__ import annotations

import json
import random
import re
from pathlib import Path

import pytest
from library_model_support import run_tool, symbol_table

from leanc.backends.cbmc.format_calls import (
    BUILD_THE_TEXT, CAST_THE_ARGUMENT, LITERAL_FORMAT, ONE_FOR_EACH, PLAIN_CONVERSIONS, UNREAD_CONVERSION, Formats, formats_in_use,
)
from leanc.backends.cbmc.library_models import called_library_functions, library_models, model_sections, refused_calls
from leanc.backends.cbmc.object_sizes import object_sizes
from leanc.backends.cbmc.text_models import STRING_ENDS, TEXT_APART, TEXT_FITS, UNKNOWN_FORMAT, with_formats_written
from leanc.rules.library_models import LOOP_OF_THE_TEXT_CHECK, TEXT_ENDS, TEXT_SCAN, TEXT_WRITERS
from leanc.rules.printf_formats import conversions, format_and_lengths, lengths_behind_the_format, parsed_format, read_arguments
from leanc.toolchain.tools import find_cbmc, find_clang

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "library_models"
TEXTS, GENERATED_TEXTS = FIXTURES / "texts.c", FIXTURES / "generated_texts.c"
CASES_OF_THE_TEXTS = 6
UNWINDING = ("--unwind", "22", "--unwinding-assertions")
CHECKS = ("--bounds-check", "--pointer-check", "--signed-overflow-check", *UNWINDING)
UNIT = "unit.c"
FORMATS, ROUNDS, SEED = 120, 1500, 20261225
FLAGS = {"d": "-+ 0", "i": "-+ 0", "u": "-0", "x": "-#0", "X": "-#0", "o": "-#0", "c": "-", "s": "-"}
LENGTHS = ("", "", "", "hh", "h", "l", "ll", "j", "z", "t")
SIGNATURE = "int snprintf(char *s, __CPROVER_size_t n, const char *format, ...)"
AS_PLAIN_C = "static int model(char *s, __CPROVER_size_t n, const char *format, void **leanc_list)"
ARGUMENT_LIST_RE = re.compile(r"^#.*$|^    __builtin_va_.*$", re.M)


def _results(directory: Path, source: str, *flags: str) -> dict[str, str]:
    (directory / UNIT).write_text(source, encoding="utf-8")
    table = symbol_table(directory, UNIT, *flags)
    called, defined = called_library_functions([table])
    assert refused_calls(table, called) == []
    models = library_models(called, defined, formats_in_use([table], called), malloc_may_fail=False, objects=lambda: object_sizes([table]))
    (directory / "library.i").write_text(models.text, encoding="utf-8")
    listed = json.loads(run_tool([str(find_cbmc()), "library.i", UNIT, *flags, *CHECKS, "--json-ui"], directory).stdout)
    [results] = [message["result"] for message in listed if "result" in message]
    failed = {result["description"] for result in results if result["status"] != "SUCCESS"}
    return {result["description"]: "FAILURE" if result["description"] in failed else "SUCCESS" for result in results}


def test_only_the_check_beside_a_call_scans_a_text_in_an_array():
    sections, formats = model_sections(), [f"%s{lengths_behind_the_format({0: 4})}"]
    texts = sections | {name: with_formats_written(sections[name], formats, are_complete=True) for name in TEXT_WRITERS}
    assert [name for name, text in texts.items() if f"{TEXT_SCAN}(" in text] == [TEXT_ENDS, "leanc_text"]
    assert texts["leanc_text"].count(f"{TEXT_SCAN}(") == 1


@pytest.mark.parametrize("optimisation", ["-O0", "-O2"])
def test_the_c_library_writes_the_text_of_the_reference(tmp_path, needs_clang, optimisation):
    built = run_tool([str(find_clang()), optimisation, "-fno-builtin", "-w", str(TEXTS), "-o", "texts"], tmp_path)
    assert built.returncode == 0, built.stderr
    run = run_tool(["./texts"], tmp_path)
    assert run.returncode == 0, sorted(set(run.stderr.splitlines()))


@pytest.mark.parametrize("case", range(CASES_OF_THE_TEXTS))
def test_the_models_write_the_text_of_the_same_reference(tmp_path, needs_cbmc, case):
    results = _results(tmp_path, TEXTS.read_text(encoding="utf-8"), f"-DCASE={case}")
    assert {"the bytes of the buffer", "the result is the length of the whole text", "NULL", TEXT_FITS, UNKNOWN_FORMAT} <= set(results)
    assert [text for text, status in results.items() if status != "SUCCESS"] == []


def _random_format(chosen: random.Random) -> str:
    text = ""
    for _ in range(chosen.choice([1, 1, 1, 2, 2, 3])):
        kind = chosen.choice("diuxXocs%dsux")
        text += chosen.choice(["", "", "a", "x=", "caf\u00e9 ", "\n", '\\"'])
        if kind == "%":
            text += "%%"
            continue
        flags = "".join(chosen.choice(FLAGS[kind]) for _ in range(chosen.choice([0, 0, 1, 1, 2, 3])))
        width = chosen.choice(["", "", "", "1", "2", "5", "9", "24", "*", "70"])
        precision = "" if kind == "c" else chosen.choice(["", "", "", ".", ".0", ".1", ".3", ".11", ".010", ".*", ".66"])
        text += f"%{flags}{width}{precision}{'' if kind in 'cs' else chosen.choice(LENGTHS)}{kind}"
    return text + chosen.choice(["", ".", " end"])


def _c_literal(text: str) -> str:
    return '"' + "".join(f"\\{byte:03o}" for byte in text.encode("utf-8")) + '"'


def _kinds(text: str) -> str:
    reads = [read for conversion in conversions(parsed_format(text)) for read in read_arguments(conversion)]
    return "".join("*" if read.is_star else "s" if read.is_string else "n" for read in reads)


def test_the_model_and_the_c_library_agree_on_random_formats_and_values(tmp_path, needs_clang):
    chosen, texts = random.Random(SEED), {}
    while len(texts) < FORMATS:
        text = _random_format(chosen)
        assert all(conversion.is_defined for conversion in conversions(parsed_format(text))), text
        texts[text] = _kinds(text)
    sections = model_sections()
    model = sections["leanc_text"] + with_formats_written(sections["snprintf"], texts, are_complete=True)
    listed = ", ".join(f'{{{_c_literal(text)}, "{kinds}"}}' for text, kinds in texts.items())
    declared = f"static const struct {{ const char *text, *kinds; }} formats[] = {{{listed}}};\nenum {{ ROUNDS = {ROUNDS} }};\n"
    (tmp_path / "models.h").write_text(ARGUMENT_LIST_RE.sub("", model).replace(SIGNATURE, AS_PLAIN_C) + declared, encoding="utf-8")
    built = run_tool([str(find_clang()), "-O0", "-w", "-I.", str(GENERATED_TEXTS), "-o", "texts"], tmp_path)
    assert built.returncode == 0, built.stderr
    run = run_tool(["./texts"], tmp_path)
    assert run.returncode == 0, run.stdout


def test_a_loop_that_writes_a_string_ends_with_the_array_that_holds_it(tmp_path, needs_cbmc):
    unknown = "".join(f"for (k = 0; k < {size}; k++) {name}[k] = nondet_int(); " for name, size in (("open", 3), ("record.name", 4), ("text", 8)))
    (tmp_path / UNIT).write_text(PROGRAM.format(body=f'char out[40]; {unknown}sprintf(out, "%s%s%s", open, record.name, text);'))
    table = symbol_table(tmp_path, UNIT)
    called, defined = called_library_functions([table])
    models = library_models(called, defined, formats_in_use([table], called), malloc_may_fail=False, objects=lambda: object_sizes([table]))
    (tmp_path / "library.i").write_text(models.text, encoding="utf-8")
    unwound = run_tool([str(find_cbmc()), "library.i", UNIT, "--unwind", "20", "--show-vcc", "--verbosity", "9"], tmp_path).stdout
    rounds = dict(re.findall(r"Unwinding loop sprintf\.(\d+) iteration (\d+)", unwound))
    assert sorted(map(int, rounds.values())) == [3, 8, 12]


PROGRAM = """#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
struct record {{ char name[4]; char next[4]; int id; }};
int nondet_int(void);
int main(void)
{{
    char open[3] = {{'a', 'b', 'c'}}, text[8] = "abc", small[4];
    const char *none = NULL;
    struct record record = {{"", "zzz", 7}};
    int k = nondet_int(), any = nondet_int();
    __CPROVER_assume(k >= 0 && k <= 2);
    {body}
    return 0;
}}
"""
WRONG = {
    "an unterminated string": ('printf("%s", open);', STRING_ENDS),
    "one character more than the array": ('printf("%.4s", open);', STRING_ENDS),
    "a precision from an argument": ('fprintf(stderr, "%.*s", 3 + k, open);', STRING_ENDS),
    "a precision that starts with a zero": ('char nine[9]; memset(nine, 97, 9); printf("%.010s", nine);', STRING_ENDS),
    "a negative precision is none": ('printf("%.*s", -1, open);', STRING_ENDS),
    "no string": ('printf("%d%s", 1, k ? text : none);', STRING_ENDS),
    "no string where nothing is read": ('printf("%.0s", none);', STRING_ENDS),
    "an unterminated string in a buffer": ('snprintf(text, 1, "%s", open);', STRING_ENDS),
    "a released string": ('char *kept = malloc(2); kept[0] = 0; free(kept); printf("%s", kept);', STRING_ENDS),
    "a number that needs one more byte": ('sprintf(small, "%d", 1000 - k);', TEXT_FITS),
    "a size one larger than the buffer": ('snprintf(small, sizeof small + 1, "%d", any);', TEXT_FITS),
    "a size below zero": ('snprintf(small, (size_t)k - 1, "%s", "four");', TEXT_FITS),
    "no buffer": ('snprintf(NULL, 1, "%d", 1);', TEXT_FITS),
    "the buffer as an argument": ('snprintf(text, sizeof text, "%s!", text);', TEXT_APART),
    "a part of the buffer as an argument": ('sprintf(text, "%c%s", 97, text + 2);', TEXT_APART),
    "a string that ends where the text starts": ('snprintf(text + 3, 5, "%s", text);', TEXT_APART),
    "an error number that stays zero": ('errno = 0; snprintf(small, sizeof small, "x"); __CPROVER_assert(errno == 0, "zero");', "zero"),
    "a text longer than an int": ('snprintf(NULL, 0, "%*d%*d", INT_MAX, 1, INT_MAX, 1);', "the length of the text that snprintf makes fits an int"),
}
RIGHT = {
    "as much as is there": 'printf("%.3s %.*s", open, 1 + k, open);',
    "an empty precision": 'printf("%.0s%.*s", open + 3, 0, open + 3);',
    "strings with a terminator": 'printf("%s %d %s", text, 1, k ? "yes" : text + 1); fprintf(stdout, "%8s", text);',
    "a text that fits exactly": 'sprintf(small, "%d", 999 - k); __CPROVER_assert(strlen(small) == 3, "holds");',
    "a text that is cut": 'int n = snprintf(small, sizeof small, "%d", 12345); __CPROVER_assert(n == 5 && strcmp(small, "123") == 0, "holds");',
    "the length only": '__CPROVER_assert(snprintf(NULL, 0, "%05d|%s", 12, text) == 9, "holds");',
    "parts of one buffer that do not touch": 'sprintf(text + 4, "%.4s", "xyz"); snprintf(text, 4, "%.3s", text + 4); '
    '__CPROVER_assert(text[0] == 120 && text[3] == 0, "holds");',
    "a zero in the text": 'int n = sprintf(text, "a%cb", 0); __CPROVER_assert(n == 3 && text[1] == 0 && text[2] == 98 && text[3] == 0, "holds");',
    "an address": 'char out[24]; int n = snprintf(out, sizeof out, "%p,", (void *)&k); __CPROVER_assert(n >= 4 && n <= 19 && out[n - 1] == 44, "holds");',
    "a string that runs on into the next member": 'for (int i = 0; i < 4; i++) record.name[i] = 97; char out[9]; char head[2] = {(char)(k ? 98 : 0)};'
    'snprintf(out, sizeof out, "%s%s", head, record.name); __CPROVER_assert(!k || (out[0] == 98 && out[4] == 97 && out[5] == 122), "holds");',
    "strings in two members": 'char out[16]; record.name[0] = 0; record.next[0] = (char)(k ? 98 : 0); record.next[1] = (char)(k == 2 ? 99 : 0); record.next[2] = 0; '
    'printf("%s%s", record.name, record.next); int n = snprintf(out, sizeof out, "%s|%3s|%-2s|%s.", record.name, record.next, record.next, record.next); '
    '__CPROVER_assert(n == 9 + k && out[0] == 124 && out[3] == (k == 0 ? 32 : k == 1 ? 98 : 99) && out[4] == 124 && out[5] == (k ? 98 : 32), "holds"); '
    '__CPROVER_assert(strlen(out) == (size_t)n && out[n - 1] == 46 && out[n - 2] == (k == 0 ? 124 : k == 1 ? 98 : 99), "holds too");',
    "bytes behind a member array": 'char head[2] = {(char)(k ? 98 : 0)}; snprintf(record.name, 8, "%s%s", head, "abcde"); '
    '__CPROVER_assert(!k || record.next[0] == 100, "holds"); __CPROVER_assert(k || record.next[0] == 101, "holds too");',
    "bytes of a record of the heap": 'struct record *r = malloc(sizeof *r); char head[2] = {(char)(k ? 98 : 0)}; r->id = 7; sprintf(r->name, "%s%s", head, '
    '"abcde"); __CPROVER_assert((!k || r->next[0] == 100) && r->id == 7, "holds");',
}


@pytest.mark.parametrize("name", WRONG)
def test_a_call_that_breaks_the_rules_of_the_c_library_is_reported(tmp_path, needs_cbmc, name):
    body, failure = WRONG[name]
    assert _results(tmp_path, PROGRAM.format(body=body))[failure] == "FAILURE"


@pytest.mark.parametrize("name", RIGHT)
def test_an_honest_call_gives_exactly_the_text_of_the_c_library(tmp_path, needs_cbmc, name):
    results = _results(tmp_path, PROGRAM.format(body=RIGHT[name]))
    assert UNKNOWN_FORMAT in results and [text for text, status in results.items() if status != "SUCCESS"] == []


LENGTH_OF_THE_ARRAY = 4
ENDS_INSIDE = f"""int at, i, most;
    __CPROVER_assume(at >= -1 && at <= 5 && most >= 0 && most <= 5);
    for (i = 0; i < 4; i++) {{ record.next[i] = nondet_int() ? 97 : 0; }}
    _Bool {TEXT_ENDS}(const char *, long, long, unsigned long), ends = at >= 0 && at + most <= 4;
    for (i = 0; i < 4; i++) {{ ends = ends || (at >= 0 && i >= at && i < at + most && record.next[i] == 0); }}
    __CPROVER_assert({TEXT_ENDS}(record.next + at, at, {LENGTH_OF_THE_ARRAY}, most) == ends, "inside the array");
    __CPROVER_assert({TEXT_ENDS}(record.next + at, at, -1, most), "an array of unknown length"); __CPROVER_assert(!{TEXT_ENDS}(NULL, 0, 4, 0), "no text"); __CPROVER_assert(!ends, "one ends");"""


def test_a_text_ends_inside_the_array_where_a_loop_finds_its_end(tmp_path, needs_cbmc):
    results = _results(tmp_path, PROGRAM.format(body=ENDS_INSIDE))
    assert [text for text, status in results.items() if status != "SUCCESS"] == ["one ends"]
    printed = run_tool([str(find_cbmc()), "library.i", UNIT, *UNWINDING], tmp_path).stdout
    rounds = {int(number) for number in re.findall(rf"^Unwinding loop {re.escape(LOOP_OF_THE_TEXT_CHECK)} iteration (\d+) ", printed, re.M)}
    assert max(rounds) == LENGTH_OF_THE_ARRAY


CALLS = """#include <stddef.h>
#include <stdio.h>
#include <wchar.h>
int (*w_writer)(char *, size_t, const char *, ...) = snprintf; struct pair { int a, b; };
void w_calls(char *out, const char *text, const wchar_t *wide, double number, long big, short small, void *any)
{
    snprintf(out, 9, "%d%%%-5s%#lx", 1, text, big);
    snprintf(out, 9, text, 1);
    sprintf(out, "%d %d", 1);
    sprintf(out, "%d%n", 1, (int *)any);
    sprintf(out, "%.2f", number);
    sprintf(out, "%'d", 1);
    sprintf(out, "%05s", text);
    sprintf(out, "%#d", 1);
    sprintf(out, "%.3c", 1);
    sprintf(out, "%lc", 1);
    sprintf(out, "%d", big);
    sprintf(out, "%ld", 1);
    sprintf(out, "%d", small);
    sprintf(out, "%s", (int *)out);
    sprintf(out, "%.*s", big, text);
    printf("%.*s", big, text);
    printf("%s", wide);
    sprintf(out, "%s%s%p", any, (unsigned char *)out, wide);
    sprintf(out, "%d%c", 1, 'a', number);
    printf("%.1f %s", number, "literal");
    printf("%d %s", number, text);
    fprintf(stderr, "%ld %s", 1, text);
    printf("%f", 1);
    printf("%u", big);
    printf("%s %d", text, *(struct pair *)any);
    printf("%f", big);
    printf("%Lf", number);
    printf("%s", 1);
    printf("%p", 1);
    printf("%hf", number);
    printf("%jc", 1);
    printf("%g%f%Lf%c%lc%p%zu%5.*e", number, 1.5f, 1.5L, 97, (wint_t)97, any, sizeof big, 1, number, number);
}
"""
PLACE_AFTER_THE_FORMAT = "argument 1 after the format"
REFUSED_LINES = {
    4: LITERAL_FORMAT, 8: LITERAL_FORMAT, 9: ONE_FOR_EACH, 10: UNREAD_CONVERSION, **dict.fromkeys(range(11, 17), PLAIN_CONVERSIONS),
    **dict.fromkeys((*range(17, 24), *range(27, 36)), CAST_THE_ARGUMENT), 36: UNREAD_CONVERSION, 37: UNREAD_CONVERSION,
}


def test_only_calls_whose_text_is_known_are_answered(tmp_path, needs_cbmc):
    (tmp_path / UNIT).write_text(CALLS)
    table = symbol_table(tmp_path, UNIT)
    called = called_library_functions([table])[0]
    reasons = {call.location.line: call.reason for call in refused_calls(table, called)}
    assert reasons.keys() == REFUSED_LINES.keys() and all(reasons[line].endswith(remedy) for line, remedy in REFUSED_LINES.items()), reasons
    assert PLACE_AFTER_THE_FORMAT in reasons[17]
    assert formats_in_use([table], called) == {
        "snprintf": Formats(("%d%%%-5s%#lx",), are_complete=False), "sprintf": Formats(("%d%c", "%s%s%p"), are_complete=False),
    }
    under_dfcc = {call.location.line: call.reason for call in refused_calls(table, called, under_dfcc=True) if call.function in TEXT_WRITERS}
    assert under_dfcc.keys() == {line for line, text in enumerate(CALLS.split("\n"), 1) if "(out, " in text or " = snprintf" in text}
    assert under_dfcc[7].endswith(BUILD_THE_TEXT)


def test_a_program_that_prints_literals_only_keeps_the_model_that_reads_nothing(tmp_path, needs_cbmc):
    (tmp_path / UNIT).write_text('#include <stdio.h>\nint main(void) { return printf("%s %d", "text", 1) + fprintf(stderr, "x"); }\n')
    table = symbol_table(tmp_path, UNIT)
    assert formats_in_use([table], called_library_functions([table])[0]) == {}


def test_a_format_with_bytes_that_are_no_utf_8_is_left_out_where_only_literals_are_printed(tmp_path, needs_cbmc):
    printing = 'printf("%s", v[0]) + printf("caf\ufffd %d", n) + fprintf(stderr, "\ufffd")'
    (tmp_path / UNIT).write_text(f"#include <stdio.h>\nint main(int n, char **v) {{ return {printing}; }}\n")
    table = symbol_table(tmp_path, UNIT)
    called = called_library_functions([table])[0]
    assert refused_calls(table, called) == [] and formats_in_use([table], called) == {"printf": Formats(("%s",), are_complete=False)}


@pytest.mark.parametrize("behind", ["zz", "", "0=", "0=8,", "0=8,x=1", "0=" + "9" * 5000])
def test_other_text_behind_a_format_tells_no_lengths(behind):
    assert format_and_lengths(f"%s\0lean_c_lengths:{behind}") == ("%s", {})
    assert format_and_lengths(f"%s\0lean_c_lengths:{behind}\0{lengths_behind_the_format({0: 8, 2: 5})}") == ("%s", {0: 8, 2: 5})


@pytest.mark.parametrize("texts", [("%d",), ("ab", "ac", "abc", "a", "bb"), ("caf\u00e9", "cafe?", "")])
def test_each_format_has_one_branch_and_every_way_out_reports_an_unknown_one(texts):
    text = with_formats_written(model_sections()["snprintf"], texts, are_complete=True)
    assert text.count("length = ") == len(texts) and text.count(UNKNOWN_FORMAT) == text.count("else {")


def test_a_refused_call_ends_its_paths_and_shows_no_text(tmp_path):
    sections = model_sections()
    refused = with_formats_written(sections["snprintf"], ("%d",), are_complete=False)
    assert "else { __CPROVER_assume(0); }" in refused and UNKNOWN_FORMAT not in refused
