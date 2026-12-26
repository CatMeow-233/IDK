from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import get_args

import pytest
from cbmc_model_text_support import models_calling

from leanc.backends.cbmc.format_calls import LITERAL_FORMAT, LITERAL_STRINGS, ONE_FOR_EACH, UNREAD_CONVERSION, formats_in_use
from leanc.backends.cbmc.library_models import (
    ARGUMENTS_NOT_VISIBLE,
    ASSIGNED_RANGE_HOOK,
    BYTES_LOST,
    DECLARED_WITH_ANOTHER_KIND_OF_TYPE,
    LOCALE_CHANGED,
    MODEL_NOT_MEASURED,
    PADDING_COMPARED,
    RefusedCall,
    called_library_functions,
    library_models,
    model_sections,
    refused_calls,
)
from leanc.backends.cbmc.object_sizes import ALLOCATORS, ObjectSizes, object_sizes
from leanc.backends.cbmc.symbol_table import SHOW_SYMBOL_TABLE, SymbolTable, parse_symbol_table
from leanc.foundation.models import Location
from leanc.rules.c_names import (
    C23_STRING_TO_NUMBER_FUNCTIONS, LIBRARY_FUNCTIONS_WITH_CBMC_MODEL, LIBRARY_FUNCTIONS_WITHOUT_CBMC_MODEL,
)
from leanc.rules.cbmc_library_models import CBMC_LIBRARY_MODELS
from leanc.rules.library_models import (
    BYTE_ARRAY_BUILT_INS,
    CHARACTER_TABLE,
    ERRNO_FUNCTION,
    HAVOC_SLICE,
    HIDDEN_PLACE,
    MEASURED_MODELS,
    OWN_ALLOCATORS,
    OWN_MODELS,
    SAME_MODEL,
    TEXT_ENDS, TEXT_WRITERS,
    own_models,
    refused_models,
)
from leanc.rules.printf_formats import conversions, parsed_format, read_arguments
from leanc.specs.model import CheckName
from leanc.toolchain.tools import find_cbmc, find_clang

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "library_models"
AGREEMENT = FIXTURES / "agreement.c"
VECTORS = FIXTURES / "vectors.c"
NUMBERS = FIXTURES / "numbers.c"
ADMITTED = FIXTURES / "admitted.c"
VIOLATED = FIXTURES / "violated.c"
TOOL_TIMEOUT_S = 240
HELPER_SECTIONS = {
    "leanc_errno_changed", "leanc_errno_unread", "leanc_allocation_may_fail", "leanc_allocation_never_fails", "leanc_memory",
    "leanc_blocks_of_elements", "leanc_blocks_of_bytes", "leanc_known_object", "leanc_known_sizes", "leanc_cleared_block",
    "leanc_listed_sizes", "leanc_listed_realloc",
    "leanc_text", "leanc_no_typed_blocks", "leanc_noted_typed_blocks", "leanc_unknown_typed_blocks", ASSIGNED_RANGE_HOOK, HIDDEN_PLACE,
    "leanc_character_class", "leanc_string_to_number", "leanc_range_error_noted", "leanc_range_error_unread",
}
NOT_MODELLED_BY_CBMC = {
    HAVOC_SLICE, TEXT_ENDS, "fputc", *SAME_MODEL, *TEXT_WRITERS, CHARACTER_TABLE, "atoll", "div", "ldiv", "lldiv", "strtoll", "strtoul", "strtoull", *C23_STRING_TO_NUMBER_FUNCTIONS,
}
DFCC_LIBRARY = "__CPROVER_contracts_library"
NO_ARRAY = ObjectSizes(0, 0, 1, True, True, False)
LONG_RECORDS = ObjectSizes(256, 256, 1, True, True, False, long_elements_stay=True)
WITHOUT_AVX = {"GLIBC_TUNABLES": "glibc.cpu.hwcaps=-AVX512F,-AVX512VL,-AVX512BW,-AVX2"}
CHECKS = ("--bounds-check", "--pointer-check", "--signed-overflow-check", "--unwinding-assertions")
MAY_FAIL = ("--malloc-may-fail", "--malloc-fail-null")
ADMITTED_PREFIX = "admitted: "
NEVER_PREFIX = "never: "
SUCCESS = "SUCCESS"
FAILURE = "FAILURE"
RESULTS_CBMC_HIDES = ("below == -255", "above == 209715200", "resized == before", "written == 44", "errno != kept", "errno != 0")


def _run(argv: list[str], cwd: Path, **env: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=TOOL_TIMEOUT_S, check=False, env=os.environ | env)


def _symbol_table(directory: Path, source: Path) -> SymbolTable:
    table = parse_symbol_table(_run([str(find_cbmc()), str(source), *SHOW_SYMBOL_TABLE], directory).stdout)
    assert not isinstance(table, str), table
    return table


def _with_own_models(directory: Path, source: Path, *, malloc_may_fail: bool = True) -> list[str]:
    table = _symbol_table(directory, source)
    called, defined = called_library_functions([table])
    assert refused_models(called) == frozenset()
    formats = formats_in_use([table], called)
    models = library_models(called, defined, formats, malloc_may_fail=malloc_may_fail, objects=lambda: object_sizes([table]))
    if models is None:
        return []
    unit = directory / "library_models.i"
    unit.write_text(models.text)
    return [str(unit)]


def _results(directory: Path, source: Path, units: list[str], *flags: str) -> dict[str, str]:
    argv = [str(find_cbmc()), str(source), *units, *flags, "--json-ui"]
    proc = _run(argv, directory)
    listed = [message["result"] for message in json.loads(proc.stdout) if "result" in message]
    assert len(listed) == 1, proc.stdout[-2000:]
    failed = {result["description"] for result in listed[0] if result["status"] != SUCCESS}
    return {result["description"]: FAILURE if result["description"] in failed else SUCCESS for result in listed[0]}


def test_every_library_function_editable_code_may_call_is_measured_or_answered_by_an_own_model():
    assert LIBRARY_FUNCTIONS_WITH_CBMC_MODEL <= OWN_MODELS | MEASURED_MODELS
    assert not LIBRARY_FUNCTIONS_WITHOUT_CBMC_MODEL & CBMC_LIBRARY_MODELS
    assert not OWN_MODELS & MEASURED_MODELS and OWN_ALLOCATORS < OWN_MODELS
    assert (OWN_MODELS | MEASURED_MODELS) - CBMC_LIBRARY_MODELS == NOT_MODELLED_BY_CBMC
    assert set(model_sections()) == (OWN_MODELS - SAME_MODEL.keys()) | HELPER_SECTIONS


def test_every_cbmc_model_that_makes_an_object_is_refused_or_one_the_object_sizes_know():
    allocating = models_calling(Path(os.path.realpath(find_cbmc())).read_bytes(), ALLOCATORS | {"__CPROVER_allocate"})
    assert ALLOCATORS < allocating
    assert refused_models(allocating) == allocating - OWN_ALLOCATORS - {"realloc", DFCC_LIBRARY}


def test_no_model_takes_a_value_from_a_function_the_harness_can_define():
    assert not [name for name, text in model_sections().items() if "nondet" in text]


def test_own_models_replace_undefined_called_functions_only():
    assert own_models({"strlen", "strcpy", "free"}, set()) == frozenset()
    assert own_models({"strcmp", "strlen"}, {"memcmp"}) == {"strcmp"}
    assert own_models({"malloc", "calloc", "free", ERRNO_FUNCTION}, set()) == {"malloc", "calloc"}
    assert own_models({"realloc"}, set()) == {"realloc", "malloc"} and own_models({"realloc"}, {"malloc"}) == {"realloc"}
    assert own_models({"bzero", "realloc"}, set()) == {"memset", "realloc", "malloc"}
    assert own_models({"memset", "calloc"}, {"malloc"}) == {"memset", "calloc"}
    assert own_models({"bzero"}, set()) == {"memset"} and own_models({"bzero"}, {"memset"}) == frozenset()


def test_the_helpers_of_the_own_models_follow_the_program():
    def text(called: set[str], malloc_may_fail: bool) -> str:
        models = library_models(called, set(), malloc_may_fail=malloc_may_fail, objects=lambda: NO_ARRAY)
        assert models is not None
        return models.text

    sections = model_sections()
    assert text({"strcmp"}, True) == sections["strcmp"]
    assert text({"puts"}, True) == sections["puts"] + sections["leanc_errno_unread"]
    assert sections["leanc_errno_changed"] + sections["leanc_allocation_may_fail"] in text({"malloc", ERRNO_FUNCTION}, True)
    assert sections["leanc_errno_changed"] + sections["leanc_allocation_never_fails"] in text({"malloc", ERRNO_FUNCTION}, False)
    assert sections["leanc_errno_unread"] + sections["leanc_allocation_may_fail"] in text({"malloc"}, True)
    assert sections["leanc_memory"] in text({"memset"}, True) and sections["leanc_memory"] not in text({"malloc"}, True)
    assert library_models({"free", "strlen"}, set(), malloc_may_fail=True, objects=lambda: NO_ARRAY) is None


def test_the_sizes_are_read_only_for_a_program_that_needs_them():
    needed = library_models({"strcmp", "puts", "malloc"}, set(), malloc_may_fail=True, objects=lambda: pytest.fail("not needed"))
    assert needed is not None and needed.functions == ("malloc", "puts", "strcmp")


def test_a_program_that_copies_memory_gets_blocks_of_bytes_at_once():
    def blocks(called: set[str], objects: ObjectSizes = NO_ARRAY) -> tuple[bool, bool | None]:
        models = library_models(called, set(), malloc_may_fail=False, objects=lambda: objects)
        of_bytes = model_sections()["leanc_blocks_of_bytes"]
        other = models.with_blocks_of_bytes
        return of_bytes in models.text, None if other is None else of_bytes in other()

    assert blocks({"malloc"}) == blocks({"calloc", "strcmp"}) == blocks({"malloc", ERRNO_FUNCTION}) == (False, True)
    assert blocks({"malloc", "memcpy"}) == blocks({"bzero", "calloc"}) == blocks({"malloc", HAVOC_SLICE}) == blocks({"realloc"}) == (True, None)
    assert blocks({"realloc"}, LONG_RECORDS) == (False, True) and blocks({"realloc", "memset"}, LONG_RECORDS) == (True, None)
    assert blocks({"memset"}) == (False, None)


def test_models_without_a_measurement_are_refused_and_cbmc_built_ins_are_not():
    assert refused_models({"sqrt", "strerror", "setlocale", "__printf_chk"}) == {"sqrt", "strerror", "setlocale", "__printf_chk"}
    assert refused_models({"__CPROVER_deallocate", HAVOC_SLICE, "strcmp", "strlen", "memchr", "project_function"}) == frozenset()
    assert refused_models({"__CPROVER_array_replace", *BYTE_ARRAY_BUILT_INS}) == BYTE_ARRAY_BUILT_INS


@pytest.mark.parametrize(
    "text, consumed",
    [
        ("plain 100%%\n", ()),
        ("%d %5.2f %zu %lc %p", ("", "", "", "", "")),
        ("%-*.*s|%#llx", ("", "", "s", "")),
        ("%s%%%s", ("s", "s")),
        ("%n", None),
        ("%hhn", None),
        ("%1$d", None),
        ("%ls", None),
        ("%S", None),
        ("%m", None),
        ("%", None),
    ],
)
def test_the_arguments_a_format_consumes(text, consumed):
    parts = parsed_format(text)
    reads = [read for conversion in conversions(parts or ()) for read in read_arguments(conversion)]
    assert (None if parts is None else tuple("s" if read.is_string else "" for read in reads)) == consumed


@pytest.mark.parametrize("optimisation", ["-O0", "-O2"])
@pytest.mark.parametrize("source", [AGREEMENT, VECTORS, NUMBERS], ids=["library", "vectors", "numbers"])
def test_the_build_agrees_with_the_reference(tmp_path, needs_clang, source, optimisation):
    flags = [optimisation, "-fno-builtin", "-msse4.1", "-w"]
    built = _run([str(find_clang()), *flags, str(source), "-lm", "-o", "agreement"], tmp_path)
    assert built.returncode == 0, built.stderr
    for env in ({}, WITHOUT_AVX):
        run = _run(["./agreement"], tmp_path, **env)
        assert run.returncode == 0, sorted(set(run.stderr.splitlines()))


@pytest.mark.parametrize(
    "source, some",
    [
        (AGREEMENT, {"strcmp", "strcat to a member", "strncat", "strncpy", "strrchr", "calloc", "htonl", "copysignf", "exit"}),
        (VECTORS, {"_mm_subs_epu16", "_mm_adds_pi16", "_mm_cvtsi128_si32", "_MM_EXTRACT_FLOAT"}),
    ],
    ids=["library", "vectors"],
)
def test_the_models_agree_with_the_same_reference(tmp_path, needs_cbmc, source, some):
    results = _results(tmp_path, source, _with_own_models(tmp_path, source), "--unwind", "14", *CHECKS)
    assert some <= set(results)
    assert [text for text, status in results.items() if status != SUCCESS] == []


PARTS_WITH_LONG_NUMBERS = {0, 3, 9, 10, 11, 12}


@pytest.mark.parametrize("part", range(13))
def test_the_models_of_characters_and_numbers_agree_with_the_same_reference(tmp_path, needs_cbmc, part):
    unwind = "24" if part in PARTS_WITH_LONG_NUMBERS else "8"
    results = _results(tmp_path, NUMBERS, _with_own_models(tmp_path, NUMBERS), f"-DPART={part}", "--unwind", unwind, *CHECKS)
    assert [text for text, status in results.items() if status != SUCCESS] == []


CALLS_IN_ORDER = """#include <ctype.h>
#include <errno.h>
#include <stdlib.h>
int nondet_int(void);
char nondet_char(void);
int main(void)
{
    char text[4] = {nondet_char(), nondet_char(), nondet_char(), 0}, *end;
    int c = nondet_int(), base = nondet_int() ? 0 : 16;
    __CPROVER_assume(c >= -1 && c <= 255);
    errno = 0;
    switch (nondet_int()) {
    case 0: return isdigit(c) && (isdigit)(c ? 48 : 49) && toupper(c) == tolower(c);
    case 1: return strtol(text, &end, base) == atol(text) && *end == 0;
    case 2: return strtoll(text, &end, base) == atoll(text) && *end == 0;
    case 3: return strtoul(text, &end, base) == strtoull(text, NULL, 10) && *end == 0;
    case 4: return atoi(text) == div(c, 7).quot || ldiv(c, 7).rem == lldiv(c, 7).quot;
    }
    return errno;
}
"""


def test_the_models_of_characters_and_numbers_pass_every_check_a_spec_can_ask_for(tmp_path, needs_cbmc):
    (tmp_path / CALLS_FILE).write_text(CALLS_IN_ORDER)
    flags = [f"--{check}-check" for check in get_args(CheckName) if check != "memory-leak"]
    results = _results(tmp_path, Path(CALLS_FILE), _with_own_models(tmp_path, Path(CALLS_FILE)), "--unwind", "6", "--unwinding-assertions", *flags)
    assert [text for text, status in results.items() if status != SUCCESS] == []


def test_the_own_models_admit_what_the_c_library_does_and_nothing_else(tmp_path, needs_cbmc):
    results = _results(tmp_path, ADMITTED, _with_own_models(tmp_path, ADMITTED), "--unwind", "8", "--unwinding-assertions", *MAY_FAIL)
    admitted = {text: status for text, status in results.items() if text.startswith(ADMITTED_PREFIX)}
    assert len(admitted) >= 25 and set(admitted.values()) == {FAILURE}, admitted
    assert [text for text, status in results.items() if status != SUCCESS and text not in admitted] == []


VIOLATIONS = (
    "memcmp region 1 readable", "memcmp region 2 readable", "strncat src/dst overlap", "strncat writes into its source",
    "tolower argument is EOF or an unsigned char", "toupper argument is EOF or an unsigned char",
    "realloc argument is dynamic object", "double free", "free argument has offset zero",
    "dereference failure: deallocated dynamic object in *block", "dereference failure: deallocated dynamic object in *emptied",
    "puts argument points to a string", "puts argument is a terminated string",
    "fputs argument points to a string", "fputs argument is a terminated string",
    "fputs stream is a FILE object", "fprintf stream is a FILE object", "fputc stream is a FILE object", "putc stream is a FILE object",
    "isdigit argument is EOF or an unsigned char", "isspace argument is EOF or an unsigned char",
    "dereference failure: pointer outside object bounds in (*return_value___ctype_b_loc)[(signed long int)(signed int)c]",
    "strtol base is 0 or 2 to 36", "strtoull base is 0 or 2 to 36",
    "the number that atoi, atol or atoll reads fits the type of the result",
    "the end pointer of a string to number function lies outside the string",
    "dereference failure: pointer outside object bounds in nptr[(signed long int)tmp_post_at]",
    "division by zero in numer / denom", "arithmetic overflow on signed division in numer / denom",
)


def test_the_own_models_report_calls_that_break_the_rules_of_the_c_library(tmp_path, needs_cbmc):
    results = _results(tmp_path, VIOLATED, _with_own_models(tmp_path, VIOLATED), "--unwind", "22", "--div-by-zero-check", *CHECKS)
    assert {text: results.get(text) for text in VIOLATIONS} == dict.fromkeys(VIOLATIONS, FAILURE)


TOO_LONG = """#include <string.h>
struct session { char user[4]; int *count; };
int main(void)
{
    int count = 1;
    struct session from = {"abc", &count}, session = {"", &count};
    size_t n = sizeof from + 1;
    CALL;
    return *session.count - 1;
}
"""
FAULTS_OF_A_CALL = {
    "memcpy(session.user, from.user, n)": {"memcpy source region readable", "memcpy destination region writeable"},
    "memmove(&session, from.user, n)": {"memmove source region readable", "memmove destination region writeable"},
    "memset(&session, 0, n)": {"memset destination region writeable"},
    "__builtin_memset(&session, 0, n)": {"memset destination region writeable"},
}


@pytest.mark.parametrize("call", FAULTS_OF_A_CALL)
def test_an_execution_ends_where_a_memory_function_gets_a_size_that_is_too_long(tmp_path, needs_cbmc, call):
    source = tmp_path / "session.c"
    source.write_text(TOO_LONG.replace("CALL", call))
    results = _results(tmp_path, source, _with_own_models(tmp_path, source), *CHECKS)
    assert {text for text, status in results.items() if status != SUCCESS} == FAULTS_OF_A_CALL[call]


ALLOCATION_WHERE_ERRNO_IS_READ = """#include <errno.h>
#include <stdlib.h>
int main(void)
{{
    errno = 0;
    char *block = {allocation};
    if ({released}) {{
        free(block);
    }}
    return errno;
}}
"""
LEAK = "dynamically allocated memory never freed"


@pytest.mark.parametrize("allocation", ["malloc(1)", "calloc(1, 1)"])
@pytest.mark.parametrize("released, status", [(0, FAILURE), (1, SUCCESS)])
def test_a_leak_is_found_where_the_program_reads_errno(tmp_path, needs_cbmc, allocation, released, status):
    source = tmp_path / "leak.c"
    source.write_text(ALLOCATION_WHERE_ERRNO_IS_READ.format(allocation=allocation, released=released))
    results = _results(tmp_path, source, _with_own_models(tmp_path, source), "--memory-leak-check")
    assert [found for text, found in results.items() if text.startswith(LEAK)] == [status]


TWO_COMPARISONS = """#include <string.h>
static int order(const char *left, const char *right) { return strcmp(left, right); }
int main(int argc, char **argv) { return order(argv[1], "c") == strcmp("a", "c"); }
"""


@pytest.mark.parametrize("optimisation", ["-O0", "-O2"])
def test_two_comparisons_of_the_same_strings_differ_in_the_build(tmp_path, needs_clang, optimisation):
    (tmp_path / "order.c").write_text(TWO_COMPARISONS)
    assert _run([str(find_clang()), optimisation, "order.c", "-o", "order"], tmp_path).returncode == 0
    assert _run(["./order", "a"], tmp_path).returncode == 0


def test_every_measured_model_is_called_by_a_reference_program(tmp_path, needs_cbmc):
    sources = (AGREEMENT, VECTORS, NUMBERS, ADMITTED)
    called = [called_library_functions([_symbol_table(tmp_path, source)])[0] for source in sources]
    assert (OWN_MODELS - {HAVOC_SLICE, TEXT_ENDS}) | MEASURED_MODELS <= frozenset().union(*called)


def test_cbmc_own_models_hide_these_results(tmp_path, needs_cbmc):
    results = _results(tmp_path, ADMITTED, [], "--unwind", "8", *MAY_FAIL)
    hidden = [text for text, status in results.items() if text.startswith(ADMITTED_PREFIX) and status == SUCCESS]
    for result in RESULTS_CBMC_HIDES:
        assert any(result in text for text in hidden), (result, hidden)


BLOCKS = """#include <stdlib.h>
#include <string.h>
struct table {{ int used; int cells[4]; }};
int nondet_int(void);
int main(void)
{{
    int given[4] = {{nondet_int(), nondet_int(), nondet_int(), nondet_int()}};
    size_t n, k;
    __CPROVER_assume(n <= 4 && k < n);
    {body}
    return 0;
}}
"""
A_BLOCK_OF_A_KNOWN_SIZE = """struct table *table = malloc(sizeof *table);
    table->used = 3;
    for (int i = 0; i < table->used; i++) table->cells[i] = given[i];
    __CPROVER_assert(table->cells[2] == given[2], "holds");"""
A_COPY_IN_A_BLOCK = """int *copy = malloc(n * sizeof *copy);
    memcpy(copy, given, n * sizeof *copy);
    __CPROVER_assert(copy[k] == given[k], "holds");"""
A_LIST_THAT_GROWS = """struct table *tables = malloc((n + 1) * sizeof *tables);
    tables[n].cells[1] = given[1];
    long *list = realloc(malloc(sizeof *list), 2 * sizeof *list);
    list[1] = given[2];
    list = realloc(list, 3 * sizeof *list);
    __CPROVER_assert(tables[n].cells[1] == given[1] && list[1] == given[2], "holds");"""
FLAGS_MOVED = """struct flagged {{ _Bool set; long id[2]; }} *flags = malloc({} * sizeof *flags);
    unsigned char before = *(unsigned char *)&flags[k].set;
    size_t size = {} * sizeof *flags;
    flags = realloc(flags, size);
    __CPROVER_assert(*(unsigned char *)&flags[{}].set {}, "holds");"""
MOVES = {"any length": ("(n + 1)", "(n + 2)"), "to a constant length": ("(n + 1)", "6"), "from a constant length": ("5", "(n + 6)")}
A_COPY_IN_ONE_CLEARED_BLOCK = A_COPY_IN_A_BLOCK.replace("malloc(", "calloc(1, ")


@pytest.mark.parametrize(
    "body",
    [
        A_BLOCK_OF_A_KNOWN_SIZE, A_COPY_IN_A_BLOCK, A_COPY_IN_ONE_CLEARED_BLOCK, A_LIST_THAT_GROWS,
        *(FLAGS_MOVED.format(old, new, "k", "== before") for old, new in MOVES.values()),
    ],
    ids=["a loop bound in it", "a copy of n elements", "a copy into one cleared block", "a list that grows", *MOVES],
)
def test_a_block_keeps_what_is_written_into_it(tmp_path, needs_cbmc, body):
    source = tmp_path / "blocks.c"
    source.write_text(BLOCKS.format(body=body))
    results = _results(tmp_path, source, _with_own_models(tmp_path, source, malloc_may_fail=False), "--unwind", "5", *CHECKS)
    assert results["holds"] == SUCCESS and FAILURE not in results.values()


@pytest.mark.parametrize("old, new", MOVES.values(), ids=MOVES)
def test_the_new_part_of_a_moved_block_holds_any_byte(tmp_path, needs_cbmc, old, new):
    source = tmp_path / "blocks.c"
    source.write_text(BLOCKS.format(body=FLAGS_MOVED.format(old, new, old, "<= 1")))
    results = _results(tmp_path, source, _with_own_models(tmp_path, source, malloc_may_fail=False), "--unwind", "5", *CHECKS)
    assert {text for text, status in results.items() if status != SUCCESS} == {"holds"}


CALLS = """#include <stdio.h>
#include <stdlib.h>
#include <string.h>
struct padded { char kind; int value; };
struct nested { struct padded cells[2]; };
struct packed { int a, b; };
union mixed { char bytes[5]; int word; };
int (*w_printer)(const char *, ...) = printf;
void w_calls(const char *text, struct padded *p, struct nested *n, struct packed *q, union mixed *u, FILE *out)
{
    printf("plain %d %s\\n", 1, "literal");
    fprintf(out, "%s", text ? "yes" : "no");
    printf("%s", text);
    printf(text);
    printf("%d %d", 1);
    printf("%d%n", 1, (int *)0);
    fprintf(out, "%.*s", 3, text);
    printf(&"%s"[1]);
    memcmp(p, p + 1, sizeof *p);
    memcmp((const char *)n, "", 1);
    memcmp(q, q + 1, sizeof *q);
    memcmp(u, "", 1);
    memcmp(text, "abc", 3);
    getenv(text);
    printf("%s", text ? "yes" : text);
    (&memcmp)(p, p + 1, sizeof *p);
    (*memcmp)(p, p + 1, sizeof *p);
    int (*compare)(const void *, const void *, size_t) = memcmp;
    compare(p, p + 1, sizeof *p);
}
"""
CALLS_FILE = "calls.c"
FORMAT_LINES = {
    14: ("literal format", LITERAL_FORMAT), 15: ("fewer arguments", ONE_FOR_EACH), 16: ("writes memory", UNREAD_CONVERSION),
    18: ("literal format", LITERAL_FORMAT),
}
FORMAT_LINES_UNDER_DFCC = FORMAT_LINES | {13: ("%s", LITERAL_STRINGS), 17: ("%.*s", LITERAL_STRINGS), 25: ("%s", LITERAL_STRINGS)}
PADDED_LINES = (19, 20, 22)
POINTER_LINES = (26, 27, 28)
POINTER_LINE = 8


@pytest.mark.parametrize("under_dfcc, format_lines", [(False, FORMAT_LINES), (True, FORMAT_LINES_UNDER_DFCC)], ids=["bounded", "inductive"])
def test_the_refused_calls_of_a_program_carry_their_place_and_reason(tmp_path, needs_cbmc, under_dfcc, format_lines):
    (tmp_path / CALLS_FILE).write_text(CALLS)
    table = _symbol_table(tmp_path, Path(CALLS_FILE))
    refused = refused_calls(table, called_library_functions([table])[0], under_dfcc=under_dfcc)
    found = {(call.location.line, call.function): call for call in refused}
    printed = {line: call.reason for (line, function), call in found.items() if function in ("printf", "fprintf")}
    assert set(printed) == {*format_lines, POINTER_LINE}
    assert all(problem in printed[line] and printed[line].endswith(remedy) for line, (problem, remedy) in format_lines.items())
    compared = {line: call.reason for (line, function), call in found.items() if function == "memcmp"}
    assert compared == dict.fromkeys(PADDED_LINES, PADDING_COMPARED) | dict.fromkeys(POINTER_LINES, ARGUMENTS_NOT_VISIBLE)
    assert MODEL_NOT_MEASURED in found[24, "getenv"].reason
    assert found[24, "getenv"].location.function == "w_calls" and found[24, "getenv"].location.file == CALLS_FILE
    assert len(refused) == len(format_lines) + 1 + len(PADDED_LINES) + len(POINTER_LINES) + 1


TYPES = """typedef struct {{ int quot, rem; }} pair; typedef struct {{ float real; }} single; typedef union {{ long whole; double real; }} either;
typedef int lanes __attribute__((vector_size(8))); typedef struct {{ struct {{ lanes at[1]; }} in; }} nested; typedef float _Complex complex;
{declared}
void w_calls(void) {{ {call}; }}
"""
INTEGER_REGISTERS = {
    "long strtol(const char *, char **, int)": "strtol(0, 0, 0)", "char *strtol(const char *, char **, int)": "strtol(0, 0, 0)",
    "pair div(int, int)": "div(1, 1)", "float *malloc(unsigned long)": "malloc(1)", "int isdigit(unsigned)": "isdigit(1)", "void free(double *)": "free(0)",
}
FLOATING_REGISTERS = {
    "float fabsf(float)": "fabsf(1)", "double copysign(double, double)": "copysign(1, 1)", "long double fabsl(long double)": "fabsl(1)",
}
OTHER_REGISTERS = {
    "float atoi(const char *)": "atoi(0)", "int isdigit(float)": "isdigit(1)", "single toupper(int)": "toupper(1)", "either labs(long)": "labs(1)",
    "lanes strtol(const char *, char **, int)": "strtol(0, 0, 0)", "nested div(int, int)": "div(1, 1)", "float rand()": "rand()",
    "complex strtoul(const char *, char **, int)": "strtoul(0, 0, 0)", "double strlen(const char *)": "strlen(0)", "long fabs(double)": "fabs(1)",
    "double copysign(double, long)": "copysign(1, 1)", "long atol(double)": "atol(1)", "long strtol(const char *, char **, float)": "strtol(0, 0, 0)",
}


@pytest.mark.parametrize("declared, call", (INTEGER_REGISTERS | FLOATING_REGISTERS | OTHER_REGISTERS).items())
def test_a_modelled_function_declared_for_other_registers_is_refused(tmp_path, needs_cbmc, declared, call):
    (tmp_path / CALLS_FILE).write_text(TYPES.format(declared=f"extern {declared};", call=call))
    table = _symbol_table(tmp_path, Path(CALLS_FILE))
    refused = refused_calls(table, called_library_functions([table])[0])
    place = Location(file=CALLS_FILE, line=3)
    assert refused == ([RefusedCall(call.partition("(")[0], DECLARED_WITH_ANOTHER_KIND_OF_TYPE, place)] if declared in OTHER_REGISTERS else [])


LOCALE_CALLS = """#define _GNU_SOURCE
#include <stdlib.h>
#include <strings.h>
locale_t newlocale(int, const char *, locale_t);
locale_t uselocale(locale_t set) { return set; }
static char *setlocale(int category, const char *name) { return category ? (char *)name : NULL; }
long w_calls(const char *text)
{
    locale_t made = newlocale(1, "", (locale_t)0);
    return uselocale(made) != made && setlocale(1, text) != NULL && READ;
}
"""


@pytest.mark.parametrize("read, refused", [("atol(text)", ["uselocale"]), ("strcasecmp(text, text)", ["uselocale"]), ("labs(3)", []), ("ldiv(3, 1).rem", [])])
def test_a_function_that_sets_the_locale_is_refused_beside_the_models_of_the_c_locale(tmp_path, needs_cbmc, read, refused):
    (tmp_path / CALLS_FILE).write_text(LOCALE_CALLS.replace("READ", read))
    table = _symbol_table(tmp_path, Path(CALLS_FILE))
    found = refused_calls(table, called_library_functions([table])[0])
    assert [(call.function, call.reason, call.location.line) for call in found] == [(name, LOCALE_CHANGED, 10) for name in refused]


def test_a_called_function_without_a_visible_reference_is_refused_without_a_place(tmp_path, needs_cbmc):
    (tmp_path / CALLS_FILE).write_text(CALLS)
    table = _symbol_table(tmp_path, Path(CALLS_FILE))
    declared = {name: table[name] for name in ("getenv", "memcmp", "printf")}
    assert {call.function: call.location for call in refused_calls(declared, frozenset(declared))} == dict.fromkeys(declared)


BUILT_INS = """void w_calls(unsigned *words, __CPROVER_size_t n)
{
    char bytes[8];
    __CPROVER_array_set(bytes, 0);
    __CPROVER_array_copy(bytes, (char *)words);
    __CPROVER_array_replace((char *)words, bytes);
    __CPROVER_havoc_slice(words, n);
}
"""


def test_the_built_ins_that_lose_bytes_are_refused_and_havoc_slice_where_no_model_answers_it(tmp_path, needs_cbmc):
    (tmp_path / CALLS_FILE).write_text(BUILT_INS)
    table = _symbol_table(tmp_path, Path(CALLS_FILE))
    called = called_library_functions([table])[0]
    refused = {call.function: call for call in refused_calls(table, called)}
    assert {name: call.location.line for name, call in refused.items()} == {
        "__CPROVER_array_set": 4, "__CPROVER_array_copy": 5, "__CPROVER_array_replace": 6,
    }
    assert all(BYTES_LOST in call.reason for call in refused.values())
    assert {call.function for call in refused_calls(table, called, under_dfcc=True)} == {*refused, HAVOC_SLICE}


HELPERS_REDEFINED = """#include <errno.h>
#include <stdlib.h>
#include <string.h>
_Bool leanc_library_allocation_fails(unsigned long size) { return size > size; }
void leanc_library_errno(void) { }
void __VERIFIER_leanc_store(char *dst, const char *bytes, unsigned long n) { }
int main(void)
{
    errno = 0;
    char *data = malloc(4);
    __CPROVER_assert(data != NULL, "never fails");
    __CPROVER_assert(data == NULL || errno == 0, "never changes errno");
    leanc_library_errno();
    int copied = 0;
    memcpy(&copied, &(int){1}, sizeof copied);
    __CPROVER_assert(copied == 1, "copies");
    __VERIFIER_leanc_store(data, data, 1);
    return leanc_library_allocation_fails(1);
}
"""


def test_a_definition_of_the_program_never_replaces_a_helper_of_the_own_models(tmp_path, needs_cbmc):
    source = tmp_path / "helpers.c"
    source.write_text(HELPERS_REDEFINED)
    results = _results(tmp_path, source, _with_own_models(tmp_path, source), *MAY_FAIL)
    assert results["never fails"] == FAILURE and results["never changes errno"] == FAILURE
    assert results["copies"] == SUCCESS
