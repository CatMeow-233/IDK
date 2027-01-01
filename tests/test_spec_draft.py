from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from leanc.foundation.errors import LeanCError, ProviderError
from leanc.foundation.models import ProviderInfo
from leanc.llm.base import SpecDraft, SpecDraftRequest
from leanc.llm.parsing import parse_spec_draft_response
from leanc.llm.prompts import build_spec_draft_prompt
from leanc.llm.prompts.spec_draft import REFUSED_DRAFT_HEADING
from leanc.pipeline.generation import DRAFT_INTERFACE_HEADER, draft_spec

GOOD_YAML = (Path(__file__).resolve().parent.parent / "examples/safe_array_get/mock/spec_draft.yaml").read_text(encoding="utf-8")
UNKNOWN_KEY_YAML = GOOD_YAML + "max_loop: 3\n"
BROKEN_YAML = "title: [\n"
HEADER = "include/clamp.h"
HEADER_TEXT = "int clamp(int x);\n"
OPEN_QUESTION = "Is INT_MIN a valid input?"
OFFLINE = ProviderError("LLM request failed after 4 attempt(s): connection error")
SPEC = "drafts/my-clamp/spec.yaml"
NOTES = "drafts/my-clamp/NOTES.md"
UNSAFE_HEADER_PATHS = (
    "../escape.h",
    "/tmp/escape.h",
    "include/clamp.c",
    "include/clamp.hpp",
    "NOTES.md",
    ".h",
    "include/../clamp.h",
    "a b.h",
    "x\n.h",
    "spec.yaml/x.h",
    f"{HEADER}/x.h",
    f"{'x' * 300}.h",
    f"{'x' * 300}/x.h",
    f"{'x/' * 3000}x.h",
)


class ScriptedDrafter:
    def __init__(self, *answers: SpecDraft | ProviderError):
        self.info = ProviderInfo(name="scripted-test", model=None, real_llm=False)
        self.answers = list(answers)
        self.requests: list[SpecDraftRequest] = []

    def generate_spec_draft(self, request: SpecDraftRequest) -> SpecDraft:
        self.requests.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, ProviderError):
            raise answer
        return answer


def _draft(root: Path, *answers: SpecDraft | ProviderError, force: bool = False) -> tuple[dict[str, str], ScriptedDrafter]:
    provider = ScriptedDrafter(*answers)
    return draft_spec("clamp an int", "my-clamp", root, provider, force=force), provider


def test_a_valid_draft_is_asked_for_once(tmp_path):
    written, provider = _draft(tmp_path, SpecDraft(GOOD_YAML))
    assert written["validation"] == "ok" and len(provider.requests) == 1


def test_a_refused_draft_is_sent_back_once_with_the_schema_error(tmp_path):
    first = SpecDraft(UNKNOWN_KEY_YAML, harness_c="int main(void) { return 1; }\n", headers={HEADER: HEADER_TEXT}, notes=OPEN_QUESTION)
    written, provider = _draft(tmp_path, first, SpecDraft(GOOD_YAML, tests_c="int main(void) { return 2; }\n"))
    assert written["validation"] == "ok" and len(provider.requests) == 2
    retry = provider.requests[1]
    assert "max_loop" in retry.refusal and retry.refused_yaml == UNKNOWN_KEY_YAML
    assert "max_loop" not in yaml.safe_load((tmp_path / SPEC).read_text(encoding="utf-8"))
    assert (tmp_path / written["harness"]).read_text(encoding="utf-8").endswith("return 1; }\n")
    assert (tmp_path / written["tests"]).read_text(encoding="utf-8").endswith("return 2; }\n")
    assert (tmp_path / written[HEADER]).read_text(encoding="utf-8") == DRAFT_INTERFACE_HEADER + HEADER_TEXT
    notes = (tmp_path / NOTES).read_text(encoding="utf-8")
    assert "the first was refused" in notes and OPEN_QUESTION in notes and "Review the interface headers" in notes


def test_a_second_refused_draft_is_written_with_its_schema_error(tmp_path):
    written, provider = _draft(tmp_path, SpecDraft(UNKNOWN_KEY_YAML), SpecDraft(UNKNOWN_KEY_YAML))
    assert "max_loop" in written["validation"] and len(provider.requests) == 2


@pytest.mark.parametrize("second", [OFFLINE, SpecDraft(BROKEN_YAML)])
def test_a_failed_second_request_keeps_the_first_draft(tmp_path, second):
    written, _ = _draft(tmp_path, SpecDraft(UNKNOWN_KEY_YAML), second)
    assert "max_loop" in written["validation"] and "no corrected draft" in written["validation"]
    assert yaml.safe_load((tmp_path / SPEC).read_text(encoding="utf-8"))["max_loop"] == 3


def test_unparsable_yaml_is_sent_back_and_refused_when_it_comes_again(tmp_path):
    written, provider = _draft(tmp_path, SpecDraft(BROKEN_YAML), SpecDraft(GOOD_YAML))
    assert written["validation"] == "ok" and "unparsable" in provider.requests[1].refusal
    with pytest.raises(ProviderError, match="unparsable"):
        _draft(tmp_path, SpecDraft(BROKEN_YAML), SpecDraft(BROKEN_YAML), force=True)


def test_the_retry_prompt_shows_the_error_and_the_refused_yaml():
    plain = SpecDraftRequest(requirement="clamp an int", spec_id="my-clamp")
    assert REFUSED_DRAFT_HEADING not in build_spec_draft_prompt(plain).user
    refused = SpecDraftRequest(requirement="clamp an int", spec_id="my-clamp", refusal="max_loop: Extra", refused_yaml=UNKNOWN_KEY_YAML)
    user = build_spec_draft_prompt(refused).user
    assert REFUSED_DRAFT_HEADING in user and "max_loop: Extra" in user and "max_loop: 3" in user


@pytest.mark.parametrize("path", UNSAFE_HEADER_PATHS)
def test_a_header_with_another_path_is_not_written(tmp_path, path):
    root = tmp_path / "project"
    root.mkdir()
    written, _ = _draft(root, SpecDraft(GOOD_YAML, headers={path: HEADER_TEXT, HEADER: HEADER_TEXT}))
    files = {str(file.relative_to(tmp_path)) for file in tmp_path.rglob("*") if file.is_file()}
    assert files == {f"project/drafts/my-clamp/{name}" for name in ("spec.yaml", "NOTES.md", "draft-meta.json", HEADER)}
    assert path not in written and "Headers not written" in (root / NOTES).read_text(encoding="utf-8")


def test_an_existing_header_is_not_overwritten_without_force(tmp_path):
    kept = tmp_path / "drafts/my-clamp" / HEADER
    kept.parent.mkdir(parents=True)
    kept.write_text("int mine;\n", encoding="utf-8")
    answer = SpecDraft(GOOD_YAML, headers={HEADER: HEADER_TEXT})
    with pytest.raises(LeanCError, match="already exists"):
        _draft(tmp_path, answer)
    assert kept.read_text(encoding="utf-8") == "int mine;\n"
    _draft(tmp_path, answer, force=True)
    assert kept.read_text(encoding="utf-8") == DRAFT_INTERFACE_HEADER + HEADER_TEXT


def test_headers_are_read_from_the_model_answer():
    answer = {"spec_yaml": GOOD_YAML, "headers": {"./include//clamp.h": "```c\nint clamp(int x);\n```"}}
    assert parse_spec_draft_response(json.dumps(answer)).headers == {HEADER: HEADER_TEXT}
    assert parse_spec_draft_response(json.dumps({"spec_yaml": GOOD_YAML})).headers == {}
