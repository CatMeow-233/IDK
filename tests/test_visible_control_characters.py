from __future__ import annotations

import logging
import re
import sys
from pathlib import Path

import pytest
from reports_support import _run_record

from leanc.cli import main
from leanc.foundation.redact import REDACTED
from leanc.foundation.status import EXIT_CODES, EXIT_USAGE, Status
from leanc.foundation.text import visible_controls
from leanc.pipeline.commands.console import Console, _RedactingFormatter, print_run_summary
from leanc.pipeline.commands.spec import _tell_reviewer
from leanc.reports.markdown.markup import finish_document

CONTROL_CHARACTERS = "".join(map(chr, [*range(0x20), *range(0x7F, 0xA0)]))
RAW_CONTROL_RE = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f]")
ESCAPE_SEQUENCE = "\x1b[2J"
SHOWN_ESCAPE_SEQUENCE = r"\x1b[2J"
STATUS_LINE = "STATUS    "
FAKE_STATUS = f"{STATUS_LINE}{Status.VERIFIED_BOUNDED.value}"
FAKE_STATUS_ON_ITS_OWN_LINE = f"x\r\n{FAKE_STATUS}\n"
SECRET = "approval\x1bkey\n0123456789"
CLEAR_SCREEN_AND_SWALLOW_THE_REST = f"{ESCAPE_SEQUENCE}\x1b[H{FAKE_STATUS}\x1bP"
SPOOFING_ASSERTIONS = f"""
    assert(idx != 3 || "{CLEAR_SCREEN_AND_SWALLOW_THE_REST}"[0] == 'x');
    if (idx == 4) __assert_fail("x\\n{FAKE_STATUS}\\n", "a.c", 1, "f");
"""


def _log_line(text: str) -> str:
    return _RedactingFormatter().format(logging.LogRecord("leanc", logging.INFO, "", 0, text, (), None))


def _input_error(text: str) -> None:
    assert main(["verify", f"{text}.yaml"]) == EXIT_USAGE


SINKS = {
    "console": lambda text: Console(as_json=False).info(text),
    "console errors": lambda text: Console(as_json=False).err(text),
    "approval review": _tell_reviewer,
    "input error": _input_error,
    "run log": lambda text: print(_log_line(text)),
    "report": lambda text: sys.stdout.write(finish_document([text])),
}


def _status_lines(shown: str) -> list[str]:
    return [line for line in shown.splitlines() if line.startswith(STATUS_LINE)]


def _files_for_people(run_dir: Path) -> list[Path]:
    return [run_dir / "leanc.log", *run_dir.glob("*.md"), *run_dir.glob("verify/*.md")]


def test_only_newline_and_tab_stay_as_they_are():
    shown = visible_controls(f"é…{CONTROL_CHARACTERS}")
    assert RAW_CONTROL_RE.search(shown) is None
    assert shown.startswith(r"é…\x00\x01") and r"\x08" + "\t\n" + r"\x0b" in shown and shown.endswith(r"\x9f")


@pytest.mark.parametrize("sink", sorted(SINKS))
def test_text_for_people_shows_control_characters(sink, capsys):
    SINKS[sink](f"a{ESCAPE_SEQUENCE}b")
    captured = capsys.readouterr()
    assert f"a{SHOWN_ESCAPE_SEQUENCE}b" in captured.out + captured.err
    assert RAW_CONTROL_RE.search(captured.out + captured.err) is None


@pytest.mark.parametrize("render", [_log_line, lambda text: finish_document([text])], ids=["run log", "report"])
def test_a_secret_with_a_control_character_and_a_newline_is_still_masked(render, monkeypatch):
    monkeypatch.setenv("LEANC_APPROVAL_KEY", SECRET)
    assert render(f"key {SECRET} end").strip() == f"key {REDACTED} end"


def test_no_field_of_a_run_prints_its_own_status_line(tmp_path, capsys):
    record = _run_record()
    record.verification = record.initial_verification
    failure = record.verification.all_failures()[0]
    failure.description = failure.inputs[0].value = FAKE_STATUS_ON_ITS_OWN_LINE
    record.verification.stages[0].summary = record.repair_rounds[0].note = FAKE_STATUS_ON_ITS_OWN_LINE
    record.messages = [FAKE_STATUS_ON_ITS_OWN_LINE]
    record.status = Status.COUNTEREXAMPLE_FOUND
    print_run_summary(record, tmp_path, Console(as_json=False))
    shown = capsys.readouterr().out
    assert shown.count(FAKE_STATUS) == 5
    assert _status_lines(shown) == [f"{STATUS_LINE}{Status.COUNTEREXAMPLE_FOUND.value}"]


def test_a_log_message_is_one_line_and_a_traceback_keeps_its_lines():
    message = ("leanc", logging.INFO, "", 0, "gate cbmc: %s", (FAKE_STATUS_ON_ITS_OWN_LINE,))
    assert _RedactingFormatter().format(logging.LogRecord(*message, None)) == f"gate cbmc: x {FAKE_STATUS}"
    error = RuntimeError("first\nsecond")
    logged = _RedactingFormatter().format(logging.LogRecord(*message, (type(error), error, None)))
    assert logged.splitlines() == [f"gate cbmc: x {FAKE_STATUS}", "RuntimeError: first", "second"]


def test_assertion_text_of_untrusted_code_cannot_fake_a_status(example_copy, capsys, needs_toolchain):
    project = example_copy("safe_array_get")
    source = project / "src/safe_array.c"
    body_start = "{\n"
    head, body = source.read_text().split(body_start, 1)
    source.write_text(f"#include <assert.h>\n{head}{body_start}{SPOOFING_ASSERTIONS}{body}")
    spec = str(project / "spec.yaml")
    assert main(["spec", "approve", spec, "--by", "reviewer", "--yes"]) == 0
    capsys.readouterr()
    assert main(["verify", spec]) == EXIT_CODES[Status.COUNTEREXAMPLE_FOUND]
    shown = capsys.readouterr().out
    (run_dir,) = (project / ".leanc/runs").iterdir()
    texts = {"stdout": shown} | {path.name: path.read_text() for path in _files_for_people(run_dir)}
    assert set(texts) == {"stdout", "leanc.log", "report.md", "verification.md"}
    for name, text in texts.items():
        assert SHOWN_ESCAPE_SEQUENCE in text and RAW_CONTROL_RE.search(text) is None, name
        real = [f"{STATUS_LINE}{Status.COUNTEREXAMPLE_FOUND.value}"] if name == "stdout" else []
        assert _status_lines(text) == real, name
