from __future__ import annotations

from pathlib import Path

from leanc.llm.base import CodeGenRequest
from leanc.llm.prompts import build_codegen_prompt
from leanc.llm.wp_prompts import GENERATION_TASK, REPAIR_TASK, TERMINATION_REQUIREMENT, wp_note
from leanc.specs.loader import load_spec, spec_to_yaml

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def _spec(name: str):
    return load_spec(EXAMPLES / name / "spec.yaml")


def _codegen_prompt(spec) -> str:
    request = CodeGenRequest(spec=spec, spec_yaml=spec_to_yaml(spec), headers={}, targets=list(spec.sources.editable))
    return build_codegen_prompt(request).user


def test_the_generator_is_asked_for_proof_annotations_without_repair_words():
    prompt = _codegen_prompt(_spec("wp_proof_repair"))
    assert GENERATION_TASK in prompt and TERMINATION_REQUIREMENT in prompt and "`index_of_max`" in prompt
    assert "FailureReport" not in prompt and "UNPROVED" not in prompt


def test_both_notes_share_the_annotation_rules():
    spec = _spec("wp_proof_repair")
    generation, repair = wp_note(spec, generation=True), wp_note(spec, generation=False)
    assert repair.replace(REPAIR_TASK, GENERATION_TASK) == generation and REPAIR_TASK in repair


def test_both_notes_name_the_code_that_wp_misreads():
    note = wp_note(_spec("wp_proof_repair"), generation=True)
    for shape in ("union", "bit-field", "defined inside a function", "conversion between pointers",
                  "pointer to a struct member", "index that is not a plain number", "two parts of one expression"):
        assert shape in note


def test_a_spec_without_the_wp_gate_gets_no_note():
    spec = _spec("safe_array_get")
    assert wp_note(spec, generation=True) is None and "Frama-C" not in _codegen_prompt(spec)
