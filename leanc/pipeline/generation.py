from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path

import yaml

from leanc.foundation.errors import (
    YAML_LOAD_ERRORS,
    LeanCError,
    MalformedAnswerError,
    ProviderError,
    SpecError,
)
from leanc.foundation.hashing import sha256_text
from leanc.foundation.models import GenerationRecord, PolicyDecision
from leanc.foundation.redact import redact
from leanc.foundation.workspace import Workspace
from leanc.lang.c_lexer import CSource
from leanc.llm.base import CodeGenRequest, SpecDraft, SpecDraftRequest
from leanc.llm.parsing import require_valid_unicode
from leanc.repair.code_rules import code_rules
from leanc.repair.policy import check_generated
from leanc.rules.definitions import find_function_definitions
from leanc.specs.approval import check_approval
from leanc.specs.loader import parse_spec_text, spec_to_yaml
from leanc.specs.model import Spec

SPEC_UNAPPROVED_PREFIX = "SPEC_UNAPPROVED"
EDITED_MEANWHILE = "changed while the model was answering: nothing was written and the edit is kept; run the command again"
MAX_GENERATION_ATTEMPTS = 3
DRAFT_ORIGIN = "ai-draft"
DRAFT_NOTE = "UNTRUSTED AI DRAFT: review spec, harness and tests, then run `leanc spec approve`"
DRAFT_SPEC_HEADER = (
    "# UNTRUSTED AI-GENERATED SPEC DRAFT (provenance.origin: ai-draft).\n"
    "# It has no effect until a human reviews it (and the harness/tests) and runs `leanc spec approve`.\n"
)
DRAFT_HARNESS_HEADER = "/* UNTRUSTED AI DRAFT harness: review before approval. */\n"
DRAFT_TESTS_HEADER = "/* UNTRUSTED AI DRAFT tests: review before approval. */\n"
DRAFT_INTERFACE_HEADER = "/* UNTRUSTED AI DRAFT interface header: review before approval. */\n"
VALID_DRAFT = "ok"
DRAFT_YAML_WIDTH = 100
SAFE_SPEC_ID_PATTERN = r"^[a-z0-9][a-z0-9._-]{0,63}$"

_SAFE_ID = re.compile(SAFE_SPEC_ID_PATTERN)
_HEADER_PATH = re.compile(r"(?:\w[\w-]{0,63}/){0,8}\w[\w.-]{0,63}\.h", re.ASCII)


class GenerationRejected(LeanCError):
    def __init__(self, message: str, decision: PolicyDecision | None = None):
        super().__init__(message)
        self.decision = decision


def _is_unchanged_echo(spec: Spec, ws: Workspace, rel: str, content: str) -> bool:
    if rel not in spec.sources.editable or not ws.exists(rel):
        return False
    try:
        current = ws.read_text(rel)
    except LeanCError:
        return False
    return current == content


def _drop_unchanged_echoes(spec: Spec, ws: Workspace, files: dict[str, str], targets: list[str]) -> list[str]:
    notes: list[str] = []
    for rel in sorted(set(files) - set(targets)):
        if _is_unchanged_echo(spec, ws, rel, files[rel]):
            del files[rel]
            notes.append(f"ignored unchanged echo of kept file {rel}")
    return notes


def _accept_target_defined_in_kept_file(spec: Spec, ws: Workspace, files: dict[str, str], decision: PolicyDecision) -> PolicyDecision:
    kept = {p: ws.read_text(p) for p in spec.sources.editable if p not in files and ws.exists(p)}
    if not kept or not any(v.rule == "MISSING_TARGET" for v in decision.violations):
        return decision
    if not any(find_function_definitions(CSource(text), spec.target.function, rel) for rel, text in kept.items()):
        return decision
    remaining = [v for v in decision.violations if v.rule != "MISSING_TARGET"]
    return PolicyDecision(allowed=not remaining, violations=remaining)


def _policy_rejection(decision: PolicyDecision) -> GenerationRejected:
    lines = [f"{v.rule}: {v.message}" + (f" ({v.file}:{v.line})" if v.file else "") for v in decision.violations]
    return GenerationRejected("generated code rejected by policy:\n  " + "\n  ".join(lines), decision)


def _write_generated(ws: Workspace, files: dict[str, str], run_dir: Path) -> list[str]:
    notes: list[str] = []
    generated_dir = run_dir / "generated"
    backup_dir = run_dir / "backup" / "before-generate"
    for rel, content in files.items():
        if ws.exists(rel):
            notes.append(_back_up_user_code(ws, rel, backup_dir))
        ws.write_text(rel, content)
        dest = generated_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")
    return notes


def _back_up_user_code(ws: Workspace, rel: str, backup_dir: Path) -> str:
    backup = backup_dir / rel
    backup.parent.mkdir(parents=True, exist_ok=True)
    backup.write_bytes(ws.read_bytes(rel))
    return f"previous {rel} backed up to {backup}"


def _refusal(spec: Spec, ws: Workspace, files: dict[str, str], targets: list[str]) -> GenerationRejected | None:
    unexpected = sorted(set(files) - set(targets))
    if unexpected:
        return GenerationRejected(f"provider returned files that were not requested: {unexpected}")
    decision = _accept_target_defined_in_kept_file(spec, ws, files, check_generated(spec, files))
    if not decision.allowed:
        return _policy_rejection(decision)
    missing = sorted(set(targets) - set(files))
    return GenerationRejected(f"provider did not generate: {missing}", decision) if missing else None


def _accepted_answer(ws: Workspace, provider, request: CodeGenRequest, run_dir: Path) -> tuple[dict[str, str], list[str]]:
    refusal: GenerationRejected | None = None
    refused: list[dict[str, str]] = []
    malformed = False
    for attempt in range(1, MAX_GENERATION_ATTEMPTS + 1):
        try:
            response = provider.generate_code(request)
        except ProviderError as exc:
            if isinstance(exc, MalformedAnswerError) and not malformed and attempt < MAX_GENERATION_ATTEMPTS:
                malformed = True
                request = replace(request, refusal="\n".join(filter(None, (str(exc), request.refusal))))
                continue
            if refusal is None:
                raise
            raise ProviderError(f"{exc}; an earlier answer was refused: {refusal}") from exc
        raw_answer = run_dir / f"generation-response-{attempt}.txt"
        raw_answer.write_text(redact(response.raw_response or ""), encoding="utf-8")
        files = dict(response.files)
        notes = [response.notes] if response.notes else []
        notes += _drop_unchanged_echoes(request.spec, ws, files, request.targets)
        refusal = _refusal(request.spec, ws, files, request.targets)
        if refusal is None:
            return files, notes + ([f"answer {attempt} was accepted; the earlier ones were refused or unreadable"] if attempt > 1 else [])
        if files in refused:
            raise GenerationRejected(f"the model repeated a refused answer: {refusal}", refusal.decision)
        refused.append(files)
        request = replace(request, refusal=str(refusal), refused_files=files)
    raise GenerationRejected(f"no usable answer in {MAX_GENERATION_ATTEMPTS} attempts; the last one: {refusal}", refusal.decision)


def _contents(ws: Workspace, rels: list[str]) -> dict[str, bytes | None]:
    return {rel: ws.read_bytes(rel) if ws.exists(rel) else None for rel in rels}


def generate_sources(
    spec: Spec,
    project_root: Path,
    provider,
    *,
    run_dir: Path,
    force: bool = False,
) -> GenerationRecord:
    ws = Workspace(project_root)
    approval = check_approval(spec, ws)
    if not approval.approved:
        raise GenerationRejected(
            f"{SPEC_UNAPPROVED_PREFIX}: refusing to generate code for an unapproved spec: " + "; ".join(approval.reasons)
        )
    targets = [p for p in spec.sources.editable if force or not ws.exists(p)]
    if not targets:
        return GenerationRecord(provider=provider.info, files={}, note="all editable sources already exist (use --force to regenerate)")
    headers = {h: ws.read_text(h) for h in spec.sources.headers}
    request = CodeGenRequest(
        spec=spec, spec_yaml=spec_to_yaml(spec), headers=headers, targets=targets, code_rules=code_rules(spec, generation=True)
    )
    run_dir.mkdir(parents=True, exist_ok=True)
    before = _contents(ws, targets)
    files, notes = _accepted_answer(ws, provider, request, run_dir)
    edited = [rel for rel, content in _contents(ws, targets).items() if content != before[rel]]
    if edited:
        raise GenerationRejected(f"{', '.join(edited)} {EDITED_MEANWHILE}")
    notes.extend(_write_generated(ws, files, run_dir))
    return GenerationRecord(
        provider=provider.info,
        files={rel: sha256_text(c) for rel, c in files.items()},
        note="; ".join(notes),
    )


def _untrusted_draft_text(draft: SpecDraft, request: SpecDraftRequest, provider) -> str:
    data = _untrusted_draft_data(draft.spec_yaml, request.requirement, request.spec_id, provider)
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=DRAFT_YAML_WIDTH)


def _untrusted_draft_data(draft_yaml: str, requirement: str, spec_id: str, provider) -> dict:
    try:
        data = yaml.safe_load(draft_yaml)
    except YAML_LOAD_ERRORS as exc:
        raise ProviderError(f"provider returned unparsable spec YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise ProviderError("provider returned a spec that is not a mapping")
    require_valid_unicode(data, "provider spec YAML")
    data["spec_id"] = spec_id
    data.setdefault("version", 1)
    data["requirement"] = requirement
    data["provenance"] = {
        "origin": DRAFT_ORIGIN,
        "generator": provider.info.name + (f":{provider.info.model}" if provider.info.model else ""),
        "note": DRAFT_NOTE,
    }
    return data


def _draft_paths(spec_id: str) -> dict[str, str]:
    base = f"drafts/{spec_id}"
    return {
        "spec": f"{base}/spec.yaml",
        "harness": f"{base}/harness_draft.c",
        "tests": f"{base}/tests_draft.c",
        "notes": f"{base}/NOTES.md",
    }


def _schema_validation(text: str, source: str) -> str:
    try:
        parse_spec_text(text, source=source)
    except SpecError as exc:
        return str(exc)
    return VALID_DRAFT


def _requested_draft(provider, request: SpecDraftRequest, source: str) -> tuple[SpecDraft, str, str]:
    first = provider.generate_spec_draft(request)
    text = ""
    try:
        text = _untrusted_draft_text(first, request, provider)
        refusal = _schema_validation(text, source)
    except ProviderError as exc:
        refusal = str(exc)
    if refusal == VALID_DRAFT:
        return first, text, refusal
    try:
        second = provider.generate_spec_draft(replace(request, refusal=refusal, refused_yaml=first.spec_yaml))
        corrected = _untrusted_draft_text(second, request, provider)
    except ProviderError as exc:
        if not text:
            raise
        return first, text, f"{refusal}; no corrected draft: {exc}"
    merged = SpecDraft(
        spec_yaml=second.spec_yaml,
        headers=second.headers or first.headers,
        harness_c=second.harness_c or first.harness_c,
        tests_c=second.tests_c or first.tests_c,
        notes=f"{second.notes or first.notes}\n\nThis is the second answer; the first was refused: {refusal}",
    )
    return merged, corrected, _schema_validation(corrected, source)


def _draft_headers(draft: SpecDraft, base: str) -> tuple[dict[str, str], str]:
    accepted = {rel: f"{base}/{rel}" for rel in draft.headers if _HEADER_PATH.fullmatch(rel)}
    refused = [rel for rel in draft.headers if rel not in accepted]
    return accepted, f"\n\nHeaders not written (not a plain relative .h path): {refused}" if refused else ""


def _review_notes(spec_id: str, provider, validation: str, provider_notes: str | None) -> str:
    return (
        f"# Draft for `{spec_id}` (UNTRUSTED)\n\n"
        f"Provider: {provider.info.name} (real LLM: {provider.info.real_llm})\n\n"
        f"Schema validation: {validation}\n\n"
        "Before approving:\n\n"
        "1. Move/rename the draft files to their final locations and fix the paths in the spec.\n"
        "2. Review every pre/postcondition against the original requirement.\n"
        "3. Review the interface headers: once approved, they are trusted files.\n"
        "4. Review the harness: are the LEANC_ASSUME constraints too strong? Are there LEANC_REACH probes?\n"
        "5. Review the trusted tests and their expected results.\n"
        "6. Run `leanc spec approve <spec.yaml> --by <your name>`.\n\n"
        f"Provider notes:\n\n{redact(provider_notes or '(none)')}\n"
    )


def draft_spec(
    requirement: str,
    spec_id: str,
    project_root: Path,
    provider,
    *,
    title: str | None = None,
    force: bool = False,
) -> dict[str, str]:
    if not _SAFE_ID.match(spec_id):
        raise SpecError(f"spec id must match {SAFE_SPEC_ID_PATTERN}")
    ws = Workspace(project_root)
    paths = _draft_paths(spec_id)
    request = SpecDraftRequest(requirement=requirement, spec_id=spec_id, title=title)
    draft, text, validation = _requested_draft(provider, request, paths["spec"])
    headers, refused_headers = _draft_headers(draft, f"drafts/{spec_id}")
    if not force:
        for p in (*paths.values(), *headers.values()):
            if ws.exists(p):
                raise LeanCError(f"{p} already exists (use --force to overwrite)")
    written: dict[str, str] = {}
    ws.write_text(paths["spec"], DRAFT_SPEC_HEADER + text)
    written["spec"] = paths["spec"]
    for rel, path in headers.items():
        ws.write_text(path, DRAFT_INTERFACE_HEADER + draft.headers[rel])
        written[rel] = path
    if draft.harness_c:
        ws.write_text(paths["harness"], DRAFT_HARNESS_HEADER + draft.harness_c)
        written["harness"] = paths["harness"]
    if draft.tests_c:
        ws.write_text(paths["tests"], DRAFT_TESTS_HEADER + draft.tests_c)
        written["tests"] = paths["tests"]
    ws.write_text(paths["notes"], _review_notes(spec_id, provider, validation, (draft.notes or "") + refused_headers))
    written["notes"] = paths["notes"]
    written["validation"] = validation
    ws.write_text(
        f"drafts/{spec_id}/draft-meta.json",
        json.dumps({"provider": provider.info.model_dump(), "validation": validation}, indent=2),
    )
    return written
