from __future__ import annotations

from leanc.llm.base import RepairRequest
from leanc.llm.cpp_prompts import cpp_system
from leanc.llm.inductive_prompts import contracts_only_note, inductive_feedback, inductive_repair_note
from leanc.llm.prompts.rendering import (
    diagnostics_beyond_failures,
    interface_summary,
    render_attempt,
    render_code_rules,
    render_diagnostics,
    render_failures,
    render_history,
)
from leanc.llm.prompts.text import (
    DEFAULT_LIMITS,
    PART_SEPARATOR,
    Prompt,
    PromptLimits,
    fence,
    finish_prompt,
    render_files,
    truncate,
)
from leanc.llm.wp_prompts import wp_note

REPAIR_SYSTEM = """\
You are the repair agent of Lean C, a spec-first verification pipeline for C17. The code you change is checked by \
independent tools - clang, the Clang Static Analyzer, ASan/UBSan/LSan tests and CBMC bounded model checking - \
against a human-approved, hash-locked spec and harness. Every candidate is policy-checked before it is verified; \
only a genuinely correct implementation passes.

HARD RULES (a violation gets the candidate rejected and wastes the round):
1. Only modify the editable source files listed in the request. NEVER modify protected files: the harness, the \
test driver, the interface headers, the spec, or leanc.h.
2. NEVER add __CPROVER_* built-ins, LEANC_* macros, or assume statements of any kind (__CPROVER_assume, \
LEANC_ASSUME, assume(), __builtin_assume, __assume, __attribute__((assume))).
3. NEVER delete, weaken or disable assertions or checks, and never remove error handling the spec requires.
4. NEVER make the function return a constant, ignore its inputs, or swallow/mask errors just to pass; never change \
the documented interface, parameter types or return codes.
5. NEVER suppress diagnostics: no #pragma clang/GCC diagnostic, no __attribute__((no_sanitize...)), no #line \
tricks, no redefinition of standard library or header macros, no main().
6. Make the MINIMAL change that fixes the ROOT CAUSE of the reported failures, keep correct behaviour everywhere \
else, stay within standard C17 and the library functions the request allows, and do not reformat unrelated code.

Answer with ONLY a JSON object (no prose, no markdown fences):
{"root_cause": "<one or two sentences>", "rationale": "<why the change fixes the root cause without weakening \
anything>", "files": {"<editable path>": "<COMPLETE new file content>"}}
Include only the files you change, each with its complete new content.
"""

PATCH_FALLBACK_NOTE = """\
NOTE: some editable files above were TRUNCATED in this request ({paths}). For those, do not answer with "files"; \
answer instead with {{"root_cause": "...", "rationale": "...", "patch": "<unified diff with a/ and b/ prefixes \
against the current files>"}}."""

LEAN_PROOF_RULES = (
    "## Lean proof rules\n"
    "The Lean files listed as editable must prove the theorem STATEMENTS defined in the protected Lean spec "
    "file (each `def <name> : Prop`), under exactly the proof names given in the spec. Use only core Lean 4 "
    "/ Std tactics (omega, simp, decide, induction, cases ...). Forbidden: sorry, admit, axiom, unsafe, "
    "partial, opaque, extern/implemented_by, native_decide or other native evaluation, set_option (except "
    "maxHeartbeats/maxRecDepth), #eval/run_cmd and other metaprogramming, new instances/notation/macros, "
    "imports other than Init, Std, the spec module and other proof modules. Never redefine model functions."
)

REPAIR_ANSWER_INSTRUCTION = (
    "Fix the root cause with a minimal change, obeying the hard rules. Answer with ONLY the JSON object "
    '{"root_cause", "rationale", "files": {path: full new content}}.'
)

DIAGNOSTICS_HEADING = "## Diagnostics (without those that only repeat a failure above)"
TRUNCATION_MARK_CHARS = 200
PROTECTED_BEYOND_SPEC_FILES = ("the spec file", "leanc.h")
EDITABLE_HEADING = "## Editable files (the ONLY files you may change)"
CONTRACTS_ONLY_HEADING = (
    "## Editable files in THIS round (only the loop-contract file may change; the other editable sources are "
    "shown below for reading)"
)


def _bullets(items: list[str]) -> str:
    return "\n".join(f"- {item}" for item in items)


def _fenced_c_or(content: str | None, label: str, limits: PromptLimits, absent: str) -> str:
    return fence(truncate(content, limits.max_context_file_chars, label=label), "c") if content else absent


def _files_quotable_in_failure_excerpts(req: RepairRequest) -> dict[str, str]:
    spec = req.spec
    quotable = dict(req.sources)
    if req.harness and spec.verification is not None:
        quotable.setdefault(spec.verification.harness, req.harness)
    if req.tests and spec.tests.driver:
        quotable.setdefault(spec.tests.driver, req.tests)
    return quotable


def _changeable_paths(req: RepairRequest) -> tuple[str, list[str]]:
    spec = req.spec
    if req.contracts_only and spec.inductive is not None:
        return CONTRACTS_ONLY_HEADING, [spec.inductive.contracts]
    return EDITABLE_HEADING, spec.editable_paths()


def _session_parts(req: RepairRequest, limits: PromptLimits) -> list[str]:
    spec = req.spec
    protected = sorted(set(spec.protected_paths()))
    notes = (
        render_code_rules(req.code_rules),
        LEAN_PROOF_RULES if spec.lean is not None else None,
        wp_note(spec, generation=False),
        inductive_repair_note(spec),
    )
    return [
        f"## Repair session for spec `{spec.spec_id}` v{spec.version}: {spec.title}",
        "## Requirement (informative)\n" + fence(truncate(req.requirement, limits.max_requirement_chars, label="requirement")),
        "## Approved spec (protected)\n" + fence(truncate(req.spec_yaml, limits.max_spec_chars, label="spec"), "yaml"),
        "## Interface\n" + interface_summary(spec),
        "## Protected files (never change)\n" + _bullets([*protected, *PROTECTED_BEYOND_SPEC_FILES]),
        *_trusted_file_parts(req, limits),
        *(note for note in notes if note),
    ]


def _round_parts(req: RepairRequest, sources: str) -> list[str]:
    changeable_heading, changeable = _changeable_paths(req)
    missing = [path for path in req.spec.editable_paths() if path not in req.sources]
    parts = [
        f"## Repair round {req.round}",
        changeable_heading + "\n" + _bullets(changeable),
        contracts_only_note(req.spec) if req.contracts_only else None,
        "## Current editable sources\n" + sources,
        "Editable files that do not exist yet: " + ", ".join(missing) if missing else None,
    ]
    return [part for part in parts if part]


def _tool_evidence_parts(req: RepairRequest, limits: PromptLimits) -> list[str]:
    failures = render_failures(req.failures, limits, _files_quotable_in_failure_excerpts(req))
    diagnostics = diagnostics_beyond_failures(req.diagnostics, req.failures, limits)
    parts = [
        "## Failures reported by the verification tools\n" + failures,
        DIAGNOSTICS_HEADING + "\n" + render_diagnostics(diagnostics, limits),
        inductive_feedback(req.spec, req.reason_codes, limits.max_item_chars),
        "## Earlier repair rounds (do not repeat rejected or reverted ideas)\n" + render_history(req.history, limits),
        render_attempt(req.last_attempt, req.round, limits) if req.last_attempt is not None else None,
    ]
    return [part for part in parts if part]


def _trusted_file_parts(req: RepairRequest, limits: PromptLimits) -> list[str]:
    per_file, total = limits.max_context_file_chars, limits.max_total_context_chars
    headers, _ = render_files(req.headers, per_file, total, label="header")
    parts = [
        "## Trusted CBMC harness (protected, read-only)\n" + _fenced_c_or(req.harness, "harness", limits, "(not available)"),
        "## Trusted test driver (protected, read-only)\n" + _fenced_c_or(req.tests, "tests", limits, "(none)"),
        "## Protected headers (read-only)\n" + headers,
    ]
    if req.protected_context:
        other_files, _ = render_files(req.protected_context, per_file, total, label="protected")
        parts.append("## Other protected files (read-only; never change them)\n" + other_files)
    return parts


def build_repair_prompt(req: RepairRequest, limits: PromptLimits = DEFAULT_LIMITS) -> Prompt:
    spec = req.spec
    sources, truncated = render_files(
        dict(req.sources), limits.max_file_chars, limits.max_total_source_chars, label="source"
    )
    round_parts = _round_parts(req, sources) + _tool_evidence_parts(req, limits)
    if truncated:
        round_parts.append(PATCH_FALLBACK_NOTE.format(paths=", ".join(truncated)))
    round_text = PART_SEPARATOR.join([*round_parts, REPAIR_ANSWER_INSTRUCTION])
    session_limit = max(0, limits.max_prompt_chars - len(round_text) - TRUNCATION_MARK_CHARS)
    session_text = truncate(PART_SEPARATOR.join(_session_parts(req, limits)), session_limit, label="session context")
    return finish_prompt(cpp_system(spec, "repair", REPAIR_SYSTEM), session_text + PART_SEPARATOR + round_text, limits)
