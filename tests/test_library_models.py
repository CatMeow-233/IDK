from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from leanc.backends.cbmc.library_models import (
    FORMAT_REMEDY,
    MODEL_NOT_MEASURED,
    PADDING_COMPARED,
    called_library_functions,
    library_models,
    model_sections,
    refused_calls,
)
from leanc.backends.cbmc.symbol_table import SHOW_SYMBOL_TABLE, SymbolTable, parse_symbol_table
from leanc.rules.c_names import LIBRARY_FUNCTIONS_WITH_CBMC_MODEL, LIBRARY_FUNCTIONS_WITHOUT_CBMC_MODEL
from leanc.rules.cbmc_library_models import CBMC_LIBRARY_MODELS
from leanc.rules.library_models import (
    ERRNO_FUNCTION,
    MEASURED_MODELS,
    OWN_MODELS,
    OWN_MODELS_WHERE_ERRNO_IS_READ,
    consumed_arguments,
    own_models,
    refused_models,
)
from leanc.toolchain.tools import find_cbmc, find_clang

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "library_models"
AGREEMENT = FIXTURES / "agreement.c"
VECTORS = FIXTURES / "vectors.c"
ADMITTED = FIXTURES / "admitted.c"
TOOL_TIMEOUT_S = 240
HELPER_SECTIONS = {"leanc_errno_changed", "leanc_errno_unread", "leanc_allocation_may_fail", "leanc_allocation_never_fails"}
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


def _with_own_models(directory: Path, source: Path) -> list[str]:
    called, defined = called_library_functions([_symbol_table(directory, source)])
    assert refused_models(called) == frozenset()
    models = library_models(called, defined, malloc_may_fail=True)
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
    return {result["description"]: result["status"] for result in listed[0]}


def test_every_library_function_editable_code_may_call_is_measured_or_answered_by_an_own_model():
    assert LIBRARY_FUNCTIONS_WITH_CBMC_MODEL <= OWN_MODELS | MEASURED_MODELS
    assert not LIBRARY_FUNCTIONS_WITHOUT_CBMC_MODEL & CBMC_LIBRARY_MODELS
    assert not OWN_MODELS & MEASURED_MODELS and OWN_MODELS_WHERE_ERRNO_IS_READ < MEASURED_MODELS
    assert OWN_MODELS | MEASURED_MODELS <= CBMC_LIBRARY_MODELS
    assert set(model_sections()) == OWN_MODELS | OWN_MODELS_WHERE_ERRNO_IS_READ | HELPER_SECTIONS


def test_own_models_replace_undefined_called_functions_only():
    assert own_models({"strlen", "memcpy", "malloc"}, set()) == frozenset()
    assert own_models({"strcmp", "strlen"}, {"memcmp"}) == {"strcmp"}
    assert own_models({"malloc", "calloc", "free", ERRNO_FUNCTION}, set()) == {"malloc", "calloc"}
    assert own_models({"realloc", ERRNO_FUNCTION}, set()) == {"realloc", "malloc"}
    assert own_models({"realloc", ERRNO_FUNCTION}, {"malloc"}) == {"realloc"}
    assert own_models({"realloc"}, set()) == {"realloc"}


def test_the_helpers_of_the_own_models_follow_the_program():
    def text(called: set[str], malloc_may_fail: bool) -> str:
        models = library_models(called, set(), malloc_may_fail=malloc_may_fail)
        assert models is not None
        return models.text

    sections = model_sections()
    assert text({"strcmp"}, True) == sections["strcmp"]
    assert text({"puts"}, True) == sections["puts"] + sections["leanc_errno_unread"]
    assert text({"malloc", ERRNO_FUNCTION}, True).endswith(sections["leanc_errno_changed"] + sections["leanc_allocation_may_fail"])
    assert text({"malloc", ERRNO_FUNCTION}, False).endswith(sections["leanc_allocation_never_fails"])
    assert library_models({"malloc", "strlen"}, set(), malloc_may_fail=True) is None


def test_models_without_a_measurement_are_refused_and_cbmc_built_ins_are_not():
    assert refused_models({"sqrt", "strtol", "isdigit", "__printf_chk"}) == {"sqrt", "strtol", "isdigit", "__printf_chk"}
    assert refused_models({"__CPROVER_deallocate", "strcmp", "strlen", "memchr", "project_function"}) == frozenset()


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
    assert consumed_arguments(text) == consumed


@pytest.mark.parametrize("optimisation", ["-O0", "-O2"])
@pytest.mark.parametrize("source", [AGREEMENT, VECTORS], ids=["library", "vectors"])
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
        (AGREEMENT, {"strcmp", "strncat", "strncpy", "strrchr", "calloc", "htonl", "copysignf", "exit"}),
        (VECTORS, {"_mm_subs_epu16", "_mm_adds_pi16", "_mm_cvtsi128_si32", "_MM_EXTRACT_FLOAT"}),
    ],
    ids=["library", "vectors"],
)
def test_the_models_agree_with_the_same_reference(tmp_path, needs_cbmc, source, some):
    results = _results(tmp_path, source, _with_own_models(tmp_path, source), "--unwind", "14", *CHECKS)
    assert some <= set(results)
    assert [text for text, status in results.items() if status != SUCCESS] == []


def test_the_own_models_admit_what_the_c_library_does_and_nothing_else(tmp_path, needs_cbmc):
    results = _results(tmp_path, ADMITTED, _with_own_models(tmp_path, ADMITTED), "--unwind", "8", "--unwinding-assertions", *MAY_FAIL)
    admitted = {text: status for text, status in results.items() if text.startswith(ADMITTED_PREFIX)}
    assert len(admitted) >= 25 and set(admitted.values()) == {FAILURE}, admitted
    assert [text for text, status in results.items() if status != SUCCESS and text not in admitted] == []


def test_every_measured_model_is_called_by_a_reference_program(tmp_path, needs_cbmc):
    called = [called_library_functions([_symbol_table(tmp_path, source)])[0] for source in (AGREEMENT, VECTORS, ADMITTED)]
    assert OWN_MODELS | MEASURED_MODELS <= frozenset().union(*called)


def test_cbmc_own_models_hide_these_results(tmp_path, needs_cbmc):
    results = _results(tmp_path, ADMITTED, [], "--unwind", "8", *MAY_FAIL)
    hidden = [text for text, status in results.items() if text.startswith(ADMITTED_PREFIX) and status == SUCCESS]
    for result in RESULTS_CBMC_HIDES:
        assert any(result in text for text in hidden), (result, hidden)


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
    strtol(text, 0, 10);
}
"""
CALLS_FILE = "calls.c"
FORMAT_LINES = {13: "%s", 14: "literal format", 15: "fewer arguments", 16: "writes memory", 17: "%.*s", 18: "literal format"}
PADDED_LINES = (19, 20, 22)
POINTER_LINE = 8


def test_the_refused_calls_of_a_program_carry_their_place_and_reason(tmp_path, needs_cbmc):
    (tmp_path / CALLS_FILE).write_text(CALLS)
    refused = refused_calls(_symbol_table(tmp_path, Path(CALLS_FILE)))
    found = {(call.location.line, call.function): call for call in refused}
    printed = {line: call.reason for (line, function), call in found.items() if function in ("printf", "fprintf")}
    assert set(printed) == {*FORMAT_LINES, POINTER_LINE}
    assert all(FORMAT_LINES[line] in printed[line] and FORMAT_REMEDY in printed[line] for line in FORMAT_LINES)
    assert {line for (line, function), call in found.items() if function == "memcmp" and call.reason == PADDING_COMPARED} == {*PADDED_LINES}
    assert MODEL_NOT_MEASURED in found[24, "strtol"].reason
    assert found[24, "strtol"].location.function == "w_calls" and found[24, "strtol"].location.file == CALLS_FILE
    assert len(refused) == len(FORMAT_LINES) + 1 + len(PADDED_LINES) + 1


HELPERS_REDEFINED = """#include <errno.h>
#include <stdlib.h>
_Bool leanc_library_allocation_fails(unsigned long size) { return size > size; }
void leanc_library_errno(void) { }
int main(void)
{
    errno = 0;
    char *data = malloc(4);
    __CPROVER_assert(data != NULL, "never fails");
    __CPROVER_assert(data == NULL || errno == 0, "never changes errno");
    leanc_library_errno();
    return leanc_library_allocation_fails(1);
}
"""


def test_a_definition_of_the_program_never_replaces_a_helper_of_the_own_models(tmp_path, needs_cbmc):
    source = tmp_path / "helpers.c"
    source.write_text(HELPERS_REDEFINED)
    results = _results(tmp_path, source, _with_own_models(tmp_path, source), *MAY_FAIL)
    assert results["never fails"] == FAILURE and results["never changes errno"] == FAILURE
