from __future__ import annotations

import pytest

from leanc.backends.counterexample import fingerprint
from leanc.backends.sanitizer.judge import (
    CUT_MARK,
    EMPTY_STDERR_NOTE,
    SHOWN_STDERR_CHARS,
    SHOWN_STDERR_LINES,
    STDERR_LABEL,
    CaseStatus,
    ExecutedCase,
    judge_case,
)
from leanc.foundation.models import FailureReport
from leanc.foundation.runner import ProcResult
from leanc.specs.model import TestCase as SpecCase

SECRET = "correct-horse-battery-staple"
FAILED_CHECK = "FAILED: midpoint(7, 7)"


def _failure(stderr: str) -> FailureReport:
    proc = ProcResult(["t"], "/", 1, None, False, False, 0.1, stdout="", stderr=stderr)
    case = ExecutedCase(SpecCase(name="mid"), proc, None, False, False, [], [], "logs/t", 5.0, 1_000_000)
    verdict = judge_case(case, set())
    assert verdict.status is CaseStatus.FAIL
    (failure,) = verdict.failures
    return failure


def _shown(stderr: str) -> str:
    head, label, shown = _failure(stderr).explanation.partition(STDERR_LABEL)
    assert label and head
    return shown


def test_the_failing_check_of_the_driver_is_shown_with_its_origin():
    assert _shown(f"start\n\n  {FAILED_CHECK}\n") == f"start | {FAILED_CHECK}"


def test_only_the_last_lines_are_shown():
    lines = [f"line {number}" for number in range(SHOWN_STDERR_LINES + 3)]
    assert _shown("\n".join(lines)).split(" | ") == lines[-SHOWN_STDERR_LINES:]


@pytest.mark.parametrize("control", ["\x1b", "\x07", "\x00", "\x9b", "\u202e", "\u200b"])
def test_control_and_format_characters_are_replaced(control):
    shown = _shown(f"FAILED{control}check\r\n")
    assert shown == "FAILED check"


def test_a_long_line_keeps_its_end_and_is_marked_as_cut():
    shown = _shown("x" * 100_000 + FAILED_CHECK)
    assert shown.startswith(CUT_MARK) and shown.endswith(FAILED_CHECK)
    assert len(shown) == len(CUT_MARK) + SHOWN_STDERR_CHARS


def test_a_secret_is_masked_before_the_cut(monkeypatch):
    monkeypatch.setenv("SERVICE_TOKEN", SECRET)
    shown = _shown(SECRET + "y" * (SHOWN_STDERR_CHARS - 5))
    assert SECRET[-5:] not in shown and shown.endswith("y")


def test_an_empty_stderr_is_said_to_be_empty():
    assert _failure(" \n\t\n").explanation.endswith(EMPTY_STDERR_NOTE)


def test_the_program_output_never_reaches_the_identity_of_the_failure():
    quiet, loud = _failure(""), _failure(FAILED_CHECK)
    assert fingerprint(quiet) == fingerprint(loud)
    assert (quiet.id, quiet.description, quiet.location) == (loud.id, loud.description, loud.location)
