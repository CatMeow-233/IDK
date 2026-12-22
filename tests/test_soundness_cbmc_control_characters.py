from __future__ import annotations

import json

import pytest
from record_layout_support import Shape

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.output import parse_cbmc_json
from leanc.backends.cbmc.symbol_table import parse_symbol_table
from leanc.backends.inductive.loops import parse_loops
from leanc.foundation.status import Outcome

BELL = "\a"
NAMES_WITH_CONTROL_BYTES = (
    'static const char *w_names[2] = {"\\a\\x01\\x1b[31m", "\\x02\\0\\x1f"};\n'
    "static const char *w_name(unsigned at) { return w_names[at & 1u]; }"
)
FIRST_BYTE = "w_name(count - 4)[0]"
INSIDE_THE_WINDOW = f"{FIRST_BYTE} - 7"
BEHIND_THE_WINDOW = f"{FIRST_BYTE} - 3"
SYMBOL = {"location": {"id": "", "namedSub": {"file": {"id": "a.c"}, "line": {"id": BELL}}}}
READERS = {
    "results": (lambda text: parse_cbmc_json(text)[1], [{"result": [{"description": BELL}]}]),
    "symbol table": (parse_symbol_table, [{"symbolTable": {"f": SYMBOL}}]),
    "loops": (parse_loops, [{"loops": [{"name": BELL}]}]),
}


def _with_raw_control_characters(messages: list[dict]) -> str:
    text = json.dumps(messages)
    raw = text.replace(json.dumps(BELL).strip('"'), BELL)
    assert BELL in raw and BELL not in text
    return raw


@pytest.mark.parametrize("reader", sorted(READERS))
def test_every_reader_of_cbmc_json_accepts_raw_control_characters_in_strings_only(reader):
    read, messages = READERS[reader]
    text = _with_raw_control_characters(messages)
    assert not isinstance(read(text), str)
    for broken in (text[:-1], text.replace(BELL, '"'), f"{BELL}{text}", text + BELL):
        assert "valid JSON" in read(broken), broken


def test_complete_messages_of_a_truncated_output_keep_raw_control_characters():
    messages, error = parse_cbmc_json(_with_raw_control_characters([{"messageText": BELL}, {"program": "CBMC"}])[:-5])
    assert messages == [{"messageText": BELL}] and error


def test_control_bytes_behind_a_pointer_do_not_stop_the_gate(tmp_path, needs_cbmc, needs_clang):
    result = run_cbmc(Shape(NAMES_WITH_CONTROL_BYTES, INSIDE_THE_WINDOW).project(tmp_path))
    assert result.outcome is Outcome.PASS, result.summary


def test_an_out_of_bounds_write_next_to_control_bytes_is_a_counterexample(tmp_path, needs_cbmc, needs_clang):
    result = run_cbmc(Shape(NAMES_WITH_CONTROL_BYTES, BEHIND_THE_WINDOW).project(tmp_path))
    assert result.outcome is Outcome.FAIL, result.summary
    assert any("window" in failure.description for failure in result.failures)
