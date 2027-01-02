from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path

import pytest
from cprover_support import measured_toolchain
from front_end_words_support import run_in
from inductive_build_support import INDUCTIVE_HARNESS, tally_context
from inductive_gate_support import VACUITY_LABEL, VERIFY_LABEL, codes, load_gate_recording, messages_edit, replay_gate
from inductive_replay_support import mutated
from record_layout_support import HARNESS_FILE, PLAIN_HEADER, SIGNATURE, SOURCE_FILE, layout_project, tally_source

from leanc.backends.approved_view import APPROVED_FILE_PROBLEMS
from leanc.backends.cbmc import gate as cbmc_gate, run_cbmc
from leanc.backends.cbmc.arbitrary_values import (
    ANOTHER_WAY, ARBITRARY_VALUE_RULE_ID, ARBITRARY_VALUES, AS_AN_INTEGER, BLOCK_OF_CONSTANT_SIZE, IGNORED, NOTES_OF_THE_LINKER, UNREAD,
    arbitrary_values, no_certain_answer,
)
from leanc.backends.cbmc.block_size_search import RECORDS_OF_A_BYTE
from leanc.foundation.models import StageResult
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome
from leanc.toolchain.tools import find_cbmc

QUOTED_NAME = ' "'
READ_BEFORE_THE_SOLVER = {"ignoring excess initializers", "ignoring new value in module ", "ignoring specification of underlying type for enum"}
IN_THE_PROJECT = "\n  * #source_location: \n    * file: src/w.c\n    * line: 7\n    * function: w_tally\n    * working_directory: /work"
OF_CBMC = "\n  * #source_location: \n    * file: <built-in-additions>\n    * line: 6\n    * working_directory: /work"
SIZE_TYPE = "\n  * type: unsignedbv\n      * width: 64\n      * #c_type: unsigned_long_int"
HARMLESS = [
    f"warning: ignoring infinity{SIZE_TYPE}{OF_CBMC}", 'warning: ignoring conflicting function declarations "f"\nold definition in module a',
    'warning: ignoring conflicting implicit function declaration "f"\n', "ignoring excess initializers", "**** WARNING: no body for function f",
]
UNCERTAIN = {
    f"warning: ignoring floatbv_typecast{SIZE_TYPE}{IN_THE_PROJECT}": ("floatbv_typecast at src/w.c:7", AS_AN_INTEGER),
    f"warning: ignoring infinity{SIZE_TYPE}{IN_THE_PROJECT}": ("infinity at src/w.c:7", ANOTHER_WAY),
    f"warning: ignoring infinity{SIZE_TYPE}{OF_CBMC}\n  0: symbol": ("infinity", ANOTHER_WAY),
    f"warning: ignoring floatbv_typecast{SIZE_TYPE.replace('width', '#source_location: file width')}{OF_CBMC}": ("floatbv_typecast", AS_AN_INTEGER),
    "warning: ignoring typecast\n  * type: struct_tag\n      * identifier: tag-flags\n  0: index": ("typecast", BLOCK_OF_CONSTANT_SIZE),
    f"warning: ignoring forall\n  * type: bool{IN_THE_PROJECT}": ("forall at src/w.c:7", ANOTHER_WAY),
    "warning: ignoring": (UNREAD, ANOTHER_WAY), "warning: ignoring something else": (UNREAD, ANOTHER_WAY),
    "warning: ignoring conflicting types of f": (UNREAD, ANOTHER_WAY),
}
RAW = {
    "floatbv_typecast": "struct s { _Bool on : 1; }; int main(void) { struct s s = {nondet_uint()}; double d = s.on; __CPROVER_assert(d <= 1, \"at most one\"); return 0; }",
    "typecast": "struct s { unsigned char low : 4, high : 4; }; int main(void) { unsigned long n = nondet_uint(); __CPROVER_assume(n > 1 && n < 9); "
    "unsigned char *b = malloc(n); __CPROVER_assume(b); b[1] = 0x21; __CPROVER_assert(((struct s *)b)[1].low == 1, \"low\"); return 0; }",
}
INDEPENDENT_OF_THE_VALUE = {"floatbv_typecast": "d <= 1", "typecast": "((struct s *)b)[1].low == 1"}
HEADER = PLAIN_HEADER.replace(SIGNATURE, f"#include <stdint.h>\nstruct cell {{ uint8_t alive : 1, age : 7; }};\n{SIGNATURE}")
SOURCE = """#include "w.h"
unsigned w_tally(const unsigned char *table, size_t count)
{
    const struct cell *cells = (const struct cell *)table;
    return count > 0 ? cells[count - 1].alive : 0;
}
"""
HARNESS = """#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    size_t count = nondet_size_t();
    LEANC_ASSUME(count >= LOWEST && count <= LOWEST + 3);
    struct cell *cells = calloc(1, count);
    LEANC_ASSUME(cells != NULL);
    cells[count - 1].age = 5;
    cells[count - 1].alive = 1;
    LEANC_ASSUME(ASSUMED);
    unsigned alive = w_tally((const unsigned char *)cells, count);
    LEANC_REACH("read");
    assert(alive == CLAIMED);
    free(cells);
    return 0;
}
"""

SOURCE_OF_BYTES = SOURCE.replace("    const struct cell *cells = (const struct cell *)table;\n", "").replace("cells[count - 1].alive", "table[count - 1] >> 1")
ASSUMED_BEHIND_THE_LAST_CLAIM = """#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    size_t count = nondet_size_t();
    LEANC_ASSUME(count >= 200 && count <= 203);
    struct cell *cells = calloc(count, sizeof *cells);
    LEANC_ASSUME(cells != NULL);
    unsigned age = w_tally((const unsigned char *)cells, count);
    assert(age <= 127);
    LEANC_ASSUME(cells[count - 1].alive == 1);
    LEANC_REACH("aged");
    return 0;
}
"""


def _messages(*texts: str) -> list[dict]:
    return [{"messageType": "WARNING", "messageText": text} for text in texts]


def test_only_the_size_of_the_memory_of_cbmc_and_notes_of_the_linker_are_harmless():
    assert arbitrary_values([*_messages(*HARMLESS), {"messageType": "STATUS-MESSAGE", "messageText": next(iter(UNCERTAIN))}]) == []


@pytest.mark.parametrize("text", UNCERTAIN)
def test_every_other_expression_that_cbmc_ignores_is_an_arbitrary_value(text):
    described, remedy = UNCERTAIN[text]
    [value] = arbitrary_values(_messages(*HARMLESS, text, text))
    assert (value.describe(), value.remedy) == (described, remedy)
    assert described in no_certain_answer([value]) and remedy in no_certain_answer([value])


@pytest.mark.usefixtures("needs_cbmc")
def test_the_program_holds_no_other_message_that_ignores_something():
    binary = Path(find_cbmc()).resolve().read_bytes()
    texts = {found.decode() for found in re.findall(rb"[ -~]*ignoring[ -~]*", binary)}
    of_the_linker = {f"ignoring {note.removesuffix(QUOTED_NAME)}" for note in NOTES_OF_THE_LINKER}
    assert texts == {IGNORED, *of_the_linker, *READ_BEFORE_THE_SOLVER}


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("expression", RAW)
def test_cbmc_only_prints_a_warning_where_it_uses_an_arbitrary_value(tmp_path, expression):
    text = f"unsigned nondet_uint(void); void *malloc(unsigned long);\n{RAW[expression]}\n"
    for name, program in (("true.c", text), ("false.c", text.replace(INDEPENDENT_OF_THE_VALUE[expression], f"!({INDEPENDENT_OF_THE_VALUE[expression]})"))):
        (tmp_path / name).write_text(program, encoding="utf-8")
        messages = json.loads(run_in(tmp_path, [str(find_cbmc()), name, "--json-ui"]).stdout)
        [results] = [message["result"] for message in messages if "result" in message]
        assert [result["status"] for result in results if result["property"] == "main.assertion.1"] == ["FAILURE"]
        assert {value.expression for value in arbitrary_values(messages)} == {expression}


def _gate(tmp_path: Path, *, lowest: int, claimed: str = "1", assumed: str = "1") -> StageResult:
    harness = HARNESS.replace("LOWEST", str(lowest)).replace("ASSUMED", assumed).replace("CLAIMED", claimed)
    return run_cbmc(layout_project(tmp_path, source=SOURCE, header=HEADER, harness=harness))


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_a_record_of_one_byte_is_read_where_every_size_of_its_block_can_be_listed(tmp_path):
    honest = _gate(tmp_path / "honest", lowest=2)
    assert honest.outcome is Outcome.PASS, honest.summary
    assert RECORDS_OF_A_BYTE.format(sizes="calloc: 2, 3, 4, 5") in honest.details["notes"] and honest.details[ARBITRARY_VALUES] == []
    wrong = _gate(tmp_path / "wrong", lowest=2, claimed="2")
    assert wrong.outcome is Outcome.FAIL and wrong.failures[0].kind == "counterexample", wrong.summary
    empty = _gate(tmp_path / "empty", lowest=2, assumed="cells[count - 1].age == 1")
    assert empty.outcome is Outcome.INCONCLUSIVE and "vacuous harness" in empty.summary, empty.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("claimed, assumed", [("1", "1"), ("2", "1"), ("count - count", "cells[count - 1].age == 1")], ids=["right", "wrong", "never reached"])
def test_an_arbitrary_value_gives_no_success_and_no_counterexample(tmp_path, claimed, assumed):
    result = _gate(tmp_path, lowest=130, claimed=claimed, assumed=assumed)
    assert result.outcome is Outcome.INCONCLUSIVE and BLOCK_OF_CONSTANT_SIZE in result.summary, result.summary
    assert result.failures == [] and result.details[ARBITRARY_VALUES]
    uncertain = [item for item in result.diagnostics if item.rule_id == ARBITRARY_VALUE_RULE_ID]
    assert uncertain and all(item.location.file in (HARNESS_FILE, SOURCE_FILE) for item in uncertain)
    assert f"assertion alive == {claimed} [main.assertion." in result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_a_probe_that_only_an_arbitrary_value_reaches_is_no_proof_of_a_run(tmp_path):
    result = run_cbmc(layout_project(tmp_path, source=SOURCE_OF_BYTES, header=HEADER, harness=ASSUMED_BEHIND_THE_LAST_CLAIM))
    assert result.outcome is Outcome.INCONCLUSIVE and BLOCK_OF_CONSTANT_SIZE in result.summary, result.summary
    assert result.details[ARBITRARY_VALUES] and result.failures == []
    assert ARBITRARY_VALUE_RULE_ID not in {item.rule_id for item in result.diagnostics}, "the run that gives the verdict holds the value too"


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("last_run_holds_it", [True, False])
def test_the_values_of_the_run_that_gives_the_verdict_count(tmp_path, monkeypatch, last_run_holds_it):
    [value] = _messages("warning: ignoring forall\n  * type: bool")

    def last_run(gate, run):
        messages = list(run.output.messages)
        run.output.messages += [value] * (not last_run_holds_it)
        return replace(run, output=replace(run.output, messages=[*messages, *[value] * last_run_holds_it]))

    monkeypatch.setattr(cbmc_gate, "run_with_known_objects", last_run)
    result = run_cbmc(layout_project(tmp_path, source=tally_source("")))
    assert result.outcome is (Outcome.INCONCLUSIVE if last_run_holds_it else Outcome.PASS), result.summary
    assert bool(result.details[ARBITRARY_VALUES]) == last_run_holds_it


@pytest.mark.parametrize("labels", [(VERIFY_LABEL,), (VACUITY_LABEL,), (VERIFY_LABEL, VACUITY_LABEL)], ids=["verify", "vacuity", "both"])
def test_the_inductive_gate_does_not_pass_beside_an_arbitrary_value(tmp_path, labels):
    recording = load_gate_recording()
    [value] = _messages(f"warning: ignoring floatbv_typecast{SIZE_TYPE}{IN_THE_PROJECT.replace(SOURCE_FILE, INDUCTIVE_HARNESS)}")
    for label in labels:
        recording = mutated(recording, label, messages_edit(lambda messages: messages.append(value)))
    ctx = tally_context(tmp_path)
    ctx.tools = measured_toolchain()
    result, _ = replay_gate(ctx, recording)
    assert result.outcome is Outcome.INCONCLUSIVE and codes(result) == [Reason.GATE_INCONCLUSIVE], result.summary
    assert result.details[ARBITRARY_VALUES] == [f"floatbv_typecast at {INDUCTIVE_HARNESS}:7"] and result.failures == []
    [problem] = result.details[APPROVED_FILE_PROBLEMS]
    assert AS_AN_INTEGER in problem and problem in result.summary
