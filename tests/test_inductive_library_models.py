from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from inductive_build_support import BOUNDED_HARNESS, CONTRACTS, INDUCTIVE_HARNESS
from inductive_replay_support import cbmc_checked
from inductive_soundness_support import NO_LOOPS

import leanc.backends.cbmc.library_models as model_choice
from leanc.backends.approved_view import APPROVED_FILE_PROBLEMS
from leanc.backends.cbmc.assumptions import OWN_MODELS_TEXT
from leanc.backends.cbmc.library_models import BLOCKS_OF_BYTES_NOTE, BYTES_LOST, LOCALE_CHANGED, PADDING_COMPARED, WRONG_BLOCK_SIZE
from leanc.backends.inductive import gate, run_inductive
from leanc.backends.inductive.library_calls import FUNCTIONS_LABEL, LIBRARY_CALLS_LABEL
from leanc.backends.inductive.problems import timed_out
from leanc.backends.inductive.program import TRUSTED_LIBRARY_STEM
from leanc.backends.inductive.runs import checked_run
from leanc.foundation.models import StageResult
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome
from leanc.pipeline.reason_codes import stage_reason_codes
from leanc.rules.inserted_checks import TEXT_WITHOUT_AN_END
from leanc.rules.library_models import HAVOC_SLICE
from leanc.specs.model import Spec
from leanc.toolchain.context import VerifyOptions, make_context

pytestmark = pytest.mark.usefixtures("needs_cbmc")

SOURCE_FILE = "src/w.c"
HEADER_FILE = "include/w.h"
SIGNATURE = "int w_put(int c)"
HEADER = f"#ifndef W_H\n#define W_H\n{SIGNATURE};\n#endif\n"
SOURCE = (
    '#include "w.h"\n#include <stdio.h>\nstatic const char w_failed[1] = {{0}};\n'
    "int w_put(int c)\n{{\n    int written = putchar({written});\n    if (written == EOF) {{\n        return -1;\n    }}\n"
    "    return w_failed[written != {written}];\n}}\n"
)
HARNESS = (
    '#include <assert.h>\n#include <stdio.h>\n#include <string.h>\n#include "leanc.h"\n#include "w.h"\n'
    "struct w_padded {{ char kind; int value; }};\n"
    "int main(void)\n{{\n    int c = nondet_int();\n    int r = w_put(c);\n"
    '    LEANC_REACH("called");\n    assert(r == 0 || r == -1);\n{more}    return 0;\n}}\n'
)
COMPARES_PADDING = (
    "    struct w_padded left = {{1, 2}}, right = {{1, 2}};\n    assert(memcmp(&left, &right, 1) == 0);\n".replace("{{", "{").replace("}}", "}")
)
MAKES_A_SLICE_ARBITRARY = "    unsigned words[2] = {1, 2};\n    __CPROVER_havoc_slice(words, sizeof words);\n"
REFUSED_LINE = 14


STATIC_PUTCHAR = "static int putchar(int c) {{ return c; }}\n" + HARNESS.replace("#include <stdio.h>\n", "").replace("return 0;", "return putchar(0);")


def _gate(tmp_path: Path, written: str, more: str = "", harness: str = HARNESS) -> StageResult:
    root = tmp_path / "proj"
    texts = {
        SOURCE_FILE: SOURCE.format(written=written),
        HEADER_FILE: HEADER,
        INDUCTIVE_HARNESS: harness.format(more=more),
        BOUNDED_HARNESS: "int main(void) { return 0; }\n",
        CONTRACTS: NO_LOOPS,
    }
    for name, text in texts.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    data = {
        "spec_id": "inductive-library",
        "version": 1,
        "title": "inductive library models",
        "requirement": "test",
        "target": {"function": "w_put", "signature": SIGNATURE, "returns": {"type": "int"}},
        "sources": {"editable": [SOURCE_FILE], "headers": [HEADER_FILE], "include_dirs": ["include"]},
        "verification": {"harness": BOUNDED_HARNESS, "unwind": 4, "timeout_s": 120},
        "inductive": {"harness": INDUCTIVE_HARNESS, "contracts": CONTRACTS, "functions": ["w_put"]},
        "gates": ["compile", "cbmc"],
    }
    options = VerifyOptions(sandbox_preference="none")
    return run_inductive(cbmc_checked(make_context(Spec.model_validate(data), root, tmp_path / "run", options)))


def test_the_own_models_are_linked_as_a_trusted_unit(tmp_path):
    result = _gate(tmp_path, "(unsigned char)c")
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["library_models"] == {"own": ["putchar"], "refused": []}
    assert f"{OWN_MODELS_TEXT}: putchar" in result.details["assumptions"]
    for mode in ("verify", "vacuity"):
        assert any(argument.endswith(f"/{TRUSTED_LIBRARY_STEM}.i") for argument in result.details["argv"][f"{mode} link"])
    assert LIBRARY_CALLS_LABEL not in result.details["argv"]


def test_a_static_function_of_the_harness_does_not_take_the_calls_of_the_editable_code(tmp_path):
    result = _gate(tmp_path, "c", harness=STATIC_PUTCHAR)
    assert result.outcome is Outcome.ERROR and "putchar$link" in result.summary, result.summary


def test_a_result_the_c_library_does_not_give_is_not_proved(tmp_path):
    result = _gate(tmp_path, "c")
    assert result.outcome is Outcome.INCONCLUSIVE, result.summary
    assert Reason.PROPERTY_UNPROVED in {code.code for code in stage_reason_codes(result)}
    assert any("w_failed" in failure.description for failure in result.failures)


COMPARES_KEYS = (
    "    char key[3] = {0}, other[3] = {0};\n    key[0] = (char)c;\n    assert((memcmp(key, other, 3) == 0) == (key[0] == 0));\n"
)
PUTS_A_BUFFER = "    char line[4] = {0, 0, 7, 7};\n    line[0] = (char)c;\n    assert(puts(line) >= -1);\n"


@pytest.mark.parametrize("function, more", [("memcmp", COMPARES_KEYS), ("puts", PUTS_A_BUFFER)], ids=["memcmp", "puts"])
def test_a_loop_of_an_own_model_is_no_obstacle(tmp_path, function, more):
    result = _gate(tmp_path, "(unsigned char)c", more)
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["library_models"] == {"own": sorted([function, "putchar"]), "refused": []}


CHARACTERS = """    char text[4] = {{0, '7', 0, 0}}, *end = text;
    text[0] = (char)c;
    errno = 0;
    long value = strtol(text, &end, 10);
    assert(isdigit((unsigned char)c) ? value % 10 == 7 && value >= 7 && end == text + {end} : value <= 7);
    assert((isspace)((unsigned char)c) == 0 || value == 7);
    assert(errno == 0 && atoi(text + 1) == 7);
"""
WITH_CHARACTERS = HARNESS.replace("<stdio.h>", "<stdio.h>\n#include <ctype.h>\n#include <errno.h>\n#include <stdlib.h>")


@pytest.mark.parametrize(("end", "outcome"), [(2, Outcome.PASS), (1, Outcome.INCONCLUSIVE)])
def test_the_character_table_and_the_numbers_keep_their_values(tmp_path, end, outcome):
    result = _gate(tmp_path, "(unsigned char)c", CHARACTERS.format(end=end), harness=WITH_CHARACTERS)
    assert result.outcome is outcome, result.summary
    assert result.details["library_models"] == {"own": ["__ctype_b_loc", "atoi", "isspace", "putchar", "strtol"], "refused": []}


NUMBER_IN_A_ROW = """    char sizes[2][2] = {{{{(char)c, {second}}}, "8"}};
    assert(atoi(sizes[0]) != 1000);
"""


@pytest.mark.parametrize(("second", "outcome"), [("0", Outcome.PASS), ("'7'", Outcome.INCONCLUSIVE)])
def test_a_number_ends_in_the_row_that_the_harness_reads(tmp_path, second, outcome):
    result = _gate(tmp_path, "(unsigned char)c", NUMBER_IN_A_ROW.format(second=second), harness=WITH_CHARACTERS)
    assert result.outcome is outcome and {TEXT_WITHOUT_AN_END in found.description for found in result.failures} <= {True}, result.summary


OTHER_LOCALE = "char *setlocale(int category, const char *name) {{ return category > 0 ? (char *)name : NULL; }}\nint main(void)"
WITH_A_LOCALE = WITH_CHARACTERS.replace("<ctype.h>", "<ctype.h>\n#include <locale.h>").replace("int main(void)", OTHER_LOCALE)
SETS_THE_LOCALE = '    char user[1] = "";\n    assert(setlocale(LC_ALL, user) != NULL);\n'


@pytest.mark.parametrize("read, outcome", [("isalpha((unsigned char)c)", Outcome.INCONCLUSIVE), ("c", Outcome.PASS)], ids=["characters", "none"])
def test_a_locale_that_the_inductive_harness_sets_is_refused_beside_the_character_table(tmp_path, read, outcome):
    result = _gate(tmp_path, "(unsigned char)c", f"{SETS_THE_LOCALE}    assert({read} >= 0 || c < 0);\n", harness=WITH_A_LOCALE)
    assert result.outcome is outcome and (LOCALE_CHANGED in result.summary) is (outcome is not Outcome.PASS), result.summary


BLOCK = (
    "    size_t n = (size_t)(c & 3) + 1;\n    char *block = malloc({size});\n    block[{last}] = 1;\n    assert(block[{last}] == 1);\n"
    "    free(block);\n"
)
READ_RIGHT = BLOCK.format(size="n * sizeof(int)", last="4 * n - 1")
HALF_IN_CBMC = BLOCK.format(size="n * 2 * sizeof(int)", last="8 * n - 1")
LONGER_IN_CBMC = BLOCK.format(size="n * (unsigned char)sizeof(char[260])", last="4 * n")
WITH_BLOCKS = HARNESS.replace("<stdio.h>", "<stdio.h>\n#include <stdlib.h>")
CLEARED_BY_NOBODY = "int *w_cleared(int n) {{ return calloc((size_t)n, sizeof(int)); }}\nint main(void)"
A_CALL_THAT_NEVER_RUNS = WITH_BLOCKS.replace("int main(void)", CLEARED_BY_NOBODY)
A_SECOND_CLAIMED_CALL = "    r = w_put(c);\n"


def _verify_runs(result: StageResult) -> int:
    return sum(Path(run.stdout_path).name.startswith("inductive-verify") for run in result.invocations if run.stdout_path)


@pytest.mark.parametrize(
    "more, outcome, repeated",
    [(READ_RIGHT, Outcome.PASS, False), (HALF_IN_CBMC, Outcome.PASS, True), (LONGER_IN_CBMC, Outcome.INCONCLUSIVE, True)],
    ids=["read right", "half the size", "a longer block"],
)
def test_the_gate_repeats_a_misread_program_with_blocks_of_bytes(tmp_path, more, outcome, repeated):
    result = _gate(tmp_path, "(unsigned char)c", more, harness=WITH_BLOCKS)
    assert result.outcome is outcome, result.summary
    assert (BLOCKS_OF_BYTES_NOTE in result.details["notes"]) == repeated
    assert all("dereference failure" in failure.description for failure in result.failures)
    assert result.details["library_models"]["own"] == ["malloc", "putchar"]
    outputs = [Path(run.stdout_path).name for run in result.invocations if run.stdout_path]
    assert [name for name in outputs if name.startswith("inductive-verify")] == ["inductive-verify.json", "inductive-verify-2.json"][: 1 + repeated]
    assert _verify_runs(result) == 1 + repeated and FUNCTIONS_LABEL not in result.details["argv"]


@pytest.mark.parametrize("more, own", [(READ_RIGHT, ["calloc", "malloc"]), ("", ["calloc"])], ids=["another one runs", "none runs"])
def test_an_allocator_that_main_does_not_reach_has_no_size_to_show(tmp_path, more, own):
    result = _gate(tmp_path, "(unsigned char)c", more, harness=A_CALL_THAT_NEVER_RUNS)
    assert result.outcome is Outcome.PASS and result.details["library_models"]["own"] == [*own, "putchar"], result.summary
    assert _verify_runs(result) == 1 and FUNCTIONS_LABEL in result.details["argv"]


def test_an_allocator_without_a_size_check_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(model_choice, "BLOCK_SIZE_CHECK", "a check no allocator makes")
    result = _gate(tmp_path, "(unsigned char)c", READ_RIGHT, harness=WITH_BLOCKS)
    assert (result.outcome, result.summary, result.failures) == (Outcome.ERROR, WRONG_BLOCK_SIZE, [])


def test_a_timed_out_run_is_not_repeated(tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "checked_run", lambda *given: replace(checked_run(*given), problem=timed_out("stopped")))
    result = _gate(tmp_path, "(unsigned char)c", HALF_IN_CBMC, harness=WITH_BLOCKS)
    assert result.outcome is Outcome.TIMEOUT and _verify_runs(result) == 1 and result.details["notes"] == []


def test_a_run_that_counts_is_not_repeated(tmp_path):
    result = _gate(tmp_path, "(unsigned char)c", A_SECOND_CLAIMED_CALL + READ_RIGHT, harness=WITH_BLOCKS)
    assert result.outcome is Outcome.ERROR and "structural rules" in result.summary, result.summary
    assert _verify_runs(result) == 1 and result.details["notes"] == []


@pytest.mark.parametrize(
    "more, summary", [(HALF_IN_CBMC, WRONG_BLOCK_SIZE), (LONGER_IN_CBMC, "")], ids=["half the size", "a longer block"]
)
def test_a_block_of_a_wrong_size_never_gives_a_verdict(tmp_path, monkeypatch, more, summary):
    monkeypatch.setattr(model_choice, "BLOCKS_OF_BYTES", model_choice.BLOCKS_OF_ELEMENTS)
    result = _gate(tmp_path, "(unsigned char)c", more, harness=WITH_BLOCKS)
    assert (result.outcome, result.failures) == (Outcome.ERROR, []) and summary in result.summary, result.summary


COPIES_WORDS = (
    "    unsigned words[4] = {1, 2, 3, 4}, copy[4] = {0, 0, 0, 0};\n    size_t last = (size_t)(c & 3);\n"
    "    memcpy(copy, words, (last + 1) * sizeof copy[0]);\n    assert(copy[last] == 0);\n"
)


def test_a_copy_into_an_array_of_the_harness_reaches_its_last_word(tmp_path):
    result = _gate(tmp_path, "(unsigned char)c", COPIES_WORDS)
    assert result.outcome is Outcome.INCONCLUSIVE, result.summary
    assert Reason.PROPERTY_UNPROVED in {code.code for code in stage_reason_codes(result)}


@pytest.mark.parametrize(
    "function, more, reason", [("memcmp", COMPARES_PADDING, PADDING_COMPARED), (HAVOC_SLICE, MAKES_A_SLICE_ARBITRARY, BYTES_LOST)]
)
def test_a_refused_call_of_the_inductive_harness_ends_the_gate_with_its_place(tmp_path, function, more, reason):
    result = _gate(tmp_path, "(unsigned char)c", more)
    assert result.outcome is Outcome.INCONCLUSIVE and reason in result.summary
    (code,) = [code for code in stage_reason_codes(result) if code.code is Reason.UNMODELLED_CALLEE]
    assert (code.location.file, code.location.line) == (INDUCTIVE_HARNESS, REFUSED_LINE)
    (refused,) = result.details["library_models"]["refused"]
    (problem,) = result.details[APPROVED_FILE_PROBLEMS]
    assert refused["function"] == function and problem in result.summary
