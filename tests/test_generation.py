from __future__ import annotations

from pathlib import Path

import pytest

from leanc.foundation.errors import MalformedAnswerError, ProviderError
from leanc.foundation.models import ProviderInfo
from leanc.foundation.workspace import Workspace
from leanc.llm.base import CodeGenRequest, GeneratedCode
from leanc.llm.prompts import build_codegen_prompt
from leanc.llm.prompts.codegen import CODEGEN_ANSWER_INSTRUCTION, REFUSED_ANSWER_HEADING
from leanc.pipeline.generation import MAX_GENERATION_ATTEMPTS, GenerationRejected, generate_sources
from leanc.repair.code_rules import code_rules
from leanc.specs.approval import approve_spec
from leanc.specs.loader import load_spec

SOURCE = "src/safe_array.c"
GOOD = (Path(__file__).resolve().parent.parent / "examples" / "safe_array_get" / SOURCE).read_text(encoding="utf-8")
STOPS_THE_PROCESS = GOOD.replace("return SAFE_ARRAY_ERR_NULL;", "abort();", 1)
ASSUMES = GOOD.replace("return SAFE_ARRAY_ERR_NULL;", "__builtin_unreachable();", 1)
MALFORMED = MalformedAnswerError("generate: malformed model answer: no JSON object")
NOT_UTF8 = b"/* \xff */\n"
USER_TEXT = b"/* my text */\n"
OFFLINE = ProviderError("LLM request failed after 4 attempt(s): connection error")


class ScriptedGenerator:
    def __init__(self, *answers: dict[str, str] | ProviderError):
        self.info = ProviderInfo(name="scripted-test", model=None, real_llm=False)
        self.answers = list(answers)
        self.requests: list[CodeGenRequest] = []

    def generate_code(self, request: CodeGenRequest) -> GeneratedCode:
        self.requests.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, ProviderError):
            raise answer
        return GeneratedCode(files=dict(answer), raw_response="raw answer")


@pytest.fixture
def project(example_copy):
    root = example_copy("safe_array_get")
    (root / SOURCE).unlink()
    spec = load_spec(root / "spec.yaml")
    approve_spec(spec, "spec.yaml", Workspace(root), approved_by="tester")
    return root, spec


def _source(text: str) -> dict[str, str]:
    return {SOURCE: text}


def _generate(project, provider: ScriptedGenerator, tmp_path: Path):
    root, spec = project
    return generate_sources(spec, root, provider, run_dir=tmp_path / "run")


def test_a_refused_answer_is_sent_back_with_its_violations_and_the_next_one_is_checked_again(project, tmp_path):
    provider = ScriptedGenerator(_source(STOPS_THE_PROCESS), {"src/other.c": "int x;\n"}, _source(GOOD))
    record = _generate(project, provider, tmp_path)
    root, spec = project
    assert (root / SOURCE).read_text() == GOOD and set(record.files) == {SOURCE}
    assert "answer 3 was accepted; the earlier ones were refused or unreadable" in record.note
    first, second, third = provider.requests
    assert (first.refusal, first.refused_files) == ("", {}) and first.code_rules == code_rules(spec, generation=True)
    assert "generated code rejected by policy" in second.refusal and "TERMINATION" in second.refusal
    assert second.refused_files == _source(STOPS_THE_PROCESS)
    assert "not requested: ['src/other.c']" in third.refusal
    prompt = build_codegen_prompt(second).user
    assert second.refusal in prompt and "abort();" in prompt and prompt.rstrip().endswith(CODEGEN_ANSWER_INSTRUCTION)
    assert prompt.startswith(build_codegen_prompt(first).user.partition(CODEGEN_ANSWER_INSTRUCTION)[0])
    assert REFUSED_ANSWER_HEADING not in build_codegen_prompt(first).user
    assert [path.name for path in sorted((tmp_path / "run").glob("generation-response-*"))] == [
        f"generation-response-{number}.txt" for number in (1, 2, 3)
    ]


def test_a_repeated_answer_ends_the_generation(project, tmp_path):
    provider = ScriptedGenerator(_source(STOPS_THE_PROCESS), _source(STOPS_THE_PROCESS), _source(GOOD))
    with pytest.raises(GenerationRejected, match="the model repeated a refused answer: generated code rejected by policy") as refused:
        _generate(project, provider, tmp_path)
    assert len(provider.requests) == 2 and {v.rule for v in refused.value.decision.violations} == {"TERMINATION"}
    assert not (project[0] / SOURCE).exists()


def test_the_attempts_are_limited_and_the_last_refusal_is_reported(project, tmp_path):
    provider = ScriptedGenerator(*(_source(f"/* {n} */\n{STOPS_THE_PROCESS}") for n in range(2)), _source(ASSUMES), _source(GOOD))
    with pytest.raises(GenerationRejected, match="ASSUMPTION_INJECTION") as refused:
        _generate(project, provider, tmp_path)
    assert str(refused.value).startswith(f"no usable answer in {MAX_GENERATION_ATTEMPTS} attempts; the last one: ")
    assert len(provider.requests) == MAX_GENERATION_ATTEMPTS and not (project[0] / SOURCE).exists()


def test_a_malformed_answer_is_retried_once_with_the_parse_error(project, tmp_path):
    provider = ScriptedGenerator(MALFORMED, _source(GOOD))
    assert set(_generate(project, provider, tmp_path).files) == {SOURCE}
    assert provider.requests[1].refusal == str(MALFORMED)
    assert str(MALFORMED) in build_codegen_prompt(provider.requests[1]).user


def test_a_second_malformed_answer_ends_the_generation(project, tmp_path):
    provider = ScriptedGenerator(MALFORMED, MALFORMED, _source(GOOD))
    with pytest.raises(MalformedAnswerError):
        _generate(project, provider, tmp_path)
    assert len(provider.requests) == 2


def test_a_malformed_answer_after_a_refused_one_keeps_the_violations(project, tmp_path):
    provider = ScriptedGenerator(_source(STOPS_THE_PROCESS), MALFORMED, _source(GOOD))
    _generate(project, provider, tmp_path)
    third = provider.requests[2]
    assert str(MALFORMED) in third.refusal and "TERMINATION" in third.refusal
    assert third.refused_files == _source(STOPS_THE_PROCESS)


def test_a_malformed_last_answer_is_named_with_the_earlier_refusal(project, tmp_path):
    provider = ScriptedGenerator(_source(STOPS_THE_PROCESS), _source(ASSUMES), MALFORMED, _source(GOOD))
    with pytest.raises(ProviderError) as failed:
        _generate(project, provider, tmp_path)
    assert str(failed.value).startswith(str(MALFORMED)) and "ASSUMPTION_INJECTION" in str(failed.value)
    assert len(provider.requests) == MAX_GENERATION_ATTEMPTS


def test_a_provider_failure_is_not_retried(project, tmp_path):
    provider = ScriptedGenerator(OFFLINE, _source(GOOD))
    with pytest.raises(ProviderError) as failed:
        _generate(project, provider, tmp_path)
    assert failed.value is OFFLINE and len(provider.requests) == 1


def test_a_provider_failure_after_a_refused_answer_keeps_the_violations(project, tmp_path):
    provider = ScriptedGenerator(_source(STOPS_THE_PROCESS), OFFLINE)
    with pytest.raises(ProviderError) as failed:
        _generate(project, provider, tmp_path)
    assert str(failed.value).startswith(str(OFFLINE)) and "TERMINATION" in str(failed.value)
    assert not (project[0] / SOURCE).exists()


@pytest.mark.parametrize("existing", [None, GOOD, NOT_UTF8], ids=["absent", "text", "bytes"])
def test_an_edit_made_while_the_model_answers_is_kept(project, tmp_path, existing):
    root, spec = project
    source = root / SOURCE
    if existing is not None:
        source.write_bytes(existing if isinstance(existing, bytes) else existing.encode())

    class EditedMeanwhile(ScriptedGenerator):
        def generate_code(self, request: CodeGenRequest) -> GeneratedCode:
            source.write_bytes(USER_TEXT)
            return super().generate_code(request)

    with pytest.raises(GenerationRejected, match=f"{SOURCE} changed while the model was answering"):
        generate_sources(spec, root, EditedMeanwhile(_source(GOOD)), run_dir=tmp_path / "run", force=True)
    assert source.read_bytes() == USER_TEXT and not (tmp_path / "run/generated").exists()


def test_an_unapproved_spec_never_reaches_the_provider(example_copy, tmp_path):
    root = example_copy("safe_array_get")
    provider = ScriptedGenerator(_source(GOOD))
    with pytest.raises(GenerationRejected, match="SPEC_UNAPPROVED"):
        generate_sources(load_spec(root / "spec.yaml"), root, provider, run_dir=tmp_path / "run")
    assert provider.requests == []
