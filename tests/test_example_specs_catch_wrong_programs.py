from __future__ import annotations

import json
from pathlib import Path

import pytest

from leanc.foundation.status import Outcome
from leanc.pipeline.controller import verify
from leanc.toolchain.context import VerifyOptions

JOIN_REPAIR = Path("mock") / "repair" / "round-1.json"


def _repaired_join(root: Path) -> str:
    return json.loads((root / JOIN_REPAIR).read_text(encoding="utf-8"))["files"]["src/join.c"]


def _shipped(source: str):
    return lambda root: (root / source).read_text(encoding="utf-8")


RING, JOIN, SPONGE = "src/ring.c", "src/join.c", "src/sponge.c"


@pytest.mark.parametrize(
    ("example", "source", "correct", "mistake", "gate", "noticed_by"),
    [
        ("ring_buffer", RING, _shipped(RING), {"capacity > RING": "capacity >= RING"}, "sanitizer", "init_errors"),
        ("runtime_memory", JOIN, _repaired_join, {"a_len > JOIN": "a_len >= JOIN"}, "sanitizer", "too_long"),
        ("runtime_memory", JOIN, _repaired_join, {"b_len > JOIN": "b_len >= JOIN"}, "sanitizer", "too_long"),
        ("inductive_sponge", SPONGE, _shipped(SPONGE), {"memset(s->acc, 0, SPONGE_OUT);": ""}, "cbmc", "check_chunked_equality"),
        (
            "inductive_sponge", SPONGE, _shipped(SPONGE),
            {"memset(s->block, 0, SPONGE_RATE);": "", "s->block[k] = 0;": ""}, "cbmc", "check_chunked_equality",
        ),
    ],
)
def test_a_wrong_program_that_the_shipped_checks_once_accepted_is_refuted(
    example_copy, needs_toolchain, tmp_path, example, source, correct, mistake, gate, noticed_by
):
    root = example_copy(example)
    text = correct(root)
    for right, wrong in mistake.items():
        assert text.count(right) == 1
        text = text.replace(right, wrong)
    options = VerifyOptions(gates=["compile", gate], check_unapproved=True)
    result = verify(root / "spec.yaml", options=options, run_dir=tmp_path / "run", candidate={source: text})
    stage = result.stage(gate)
    assert stage.outcome is Outcome.FAIL
    assert {noticed_by in failure.id for failure in stage.failures} == {True}
