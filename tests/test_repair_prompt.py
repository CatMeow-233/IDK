from __future__ import annotations

import os
from dataclasses import replace

import pytest
from inductive_iset_support import CONTRACTS, SOURCE, SPEC_FILE, iset_project
from inductive_repair_support import STEP_FAILURE, inductive_stage, verification

from leanc.foundation.models import CounterexampleInput, Diagnostic, FailureReport, Location, TraceStep
from leanc.foundation.status import Outcome
from leanc.llm.base import AttemptFeedback, RepairRequest
from leanc.llm.prompts import DEFAULT_LIMITS, build_repair_prompt
from leanc.llm.prompts.repair import REPAIR_ANSWER_INSTRUCTION
from leanc.specs.loader import load_spec, spec_to_yaml

HARNESS_TEXT = "int main(void) { return 7171; }\n"
DRIVER_TEXT = "int main(void) { return 7272; }\n"
HEADER_TEXT = "int header_marker(void);\n"
CONTEXT_TEXT = "int inductive_harness_marker(void);\n"
FIRST_SOURCE, SECOND_SOURCE = "int first_round(void);\n", "int second_round(void);\n"


@pytest.fixture
def spec(tmp_path):
    return load_spec(iset_project(tmp_path, "fixed", with_contracts=False) / SPEC_FILE)


def _counterexample(number: int, steps: int = 3, **over) -> FailureReport:
    fields = {
        "id": f"cbmc:f.assertion.{number}",
        "kind": "counterexample",
        "tool": "cbmc",
        "property_id": f"f.assertion.{number}",
        "description": f"assertion number {number}",
        "location": Location(file=SOURCE, line=number),
        "inputs": [CounterexampleInput(name="n", value="1")],
        "trace": [TraceStep(kind="assignment", text=f"x = {step}") for step in range(steps)],
        "explanation": f"explanation of {number}",
    }
    return FailureReport(**{**fields, **over})


def _request(spec, **over) -> RepairRequest:
    fields = {
        "requirement": spec.requirement,
        "spec": spec,
        "spec_yaml": spec_to_yaml(spec),
        "round": 1,
        "sources": {SOURCE: FIRST_SOURCE},
        "headers": {"include/iset.h": HEADER_TEXT},
        "harness": HARNESS_TEXT,
        "tests": DRIVER_TEXT,
        "diagnostics": [],
        "failures": [_counterexample(1)],
        "history": [],
        "protected_context": {"harness/inductive.c": CONTEXT_TEXT},
    }
    return RepairRequest(**{**fields, **over})


def _later_round(spec) -> RepairRequest:
    return _request(
        spec,
        round=3,
        sources={SOURCE: SECOND_SOURCE, CONTRACTS: "{}\n"},
        failures=[_counterexample(2)],
        diagnostics=[Diagnostic(tool="clang", message="unused")],
        history=[{"round": 2, "note": "reverted"}],
        contracts_only=True,
        last_attempt=AttemptFeedback(round=2, diff="+int x;\n"),
        reason_codes=verification(inductive_stage(Outcome.INCONCLUSIVE, [STEP_FAILURE])).reason_codes,
    )


def test_everything_that_stays_the_same_in_a_session_comes_first(spec):
    first, later = build_repair_prompt(_request(spec)), build_repair_prompt(_later_round(spec))
    prefix = os.path.commonprefix([first.user, later.user])
    assert first.system == later.system
    for constant in (HARNESS_TEXT, DRIVER_TEXT, HEADER_TEXT, CONTEXT_TEXT, "## Interface", "## Inductive loop contracts"):
        assert constant in prefix, constant
    for changing in (FIRST_SOURCE, SECOND_SOURCE, "THIS ROUND", "assertion number", "(cbmc)"):
        assert changing not in prefix, changing
    assert first.user.rstrip().endswith(REPAIR_ANSWER_INSTRUCTION)


def test_a_prompt_over_the_cap_loses_trusted_context_before_sources_and_evidence(spec):
    request = replace(_later_round(spec), harness=HARNESS_TEXT + "/* filler */\n" * 1_000)
    full = build_repair_prompt(request).user
    limits = replace(DEFAULT_LIMITS, max_prompt_chars=len(full) - 5_000)
    cut = build_repair_prompt(request, limits).user
    assert len(cut) <= limits.max_prompt_chars and "session context truncated" in cut
    round_part = full[full.index("## Repair round 3") :]
    assert cut.endswith(round_part)
