from __future__ import annotations

from leanc.llm.base import CodeGenRequest
from leanc.llm.cpp_prompts import cpp_system
from leanc.llm.prompts.rendering import interface_summary, render_code_rules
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

CODEGEN_SYSTEM = """\
You are the code generator of Lean C, a spec-first pipeline for C17. Your output is NOT trusted: it will be \
compiled with clang (C17, -Wall -Wextra -Wpedantic), analysed by the Clang Static Analyzer, run against \
human-written tests under ASan/UBSan/LSan, and checked by CBMC against a human-approved harness. Only genuinely \
correct code passes; a policy checker rejects forbidden constructs before anything runs.

Rules:
1. Implement exactly the approved interface: the function signature and semantics given by the spec and the \
protected headers. #include the headers; never re-declare, change or add to them, and never change the signature, \
the parameter types or the documented return codes.
2. Standard C17 only, and of the C library only the functions the request allows: no compiler-specific extensions, \
no inline assembly, and no main() (the harness and the test driver provide main).
3. Never use __CPROVER_* built-ins, LEANC_* macros, assume statements (__CPROVER_assume, assume(), \
__builtin_assume, __assume), #pragma diagnostic suppression, or __attribute__((no_sanitize...)).
4. Handle every documented error case and every input the preconditions allow: no out-of-bounds access, NULL \
dereference, signed overflow, invalid shift, division by zero, uninitialised read or memory leak. When one part of \
an expression changes what another part reads (table[n - trim(&n)]), write the parts as separate statements: C does \
not fix their order. Do not assign a struct literal that reads the same struct (s = (struct pair){s.b, s.a}); build it \
in a second variable first.
5. Never return constants or ignore inputs to satisfy tests; implement the specified behaviour.
6. Each file must be complete and compile on its own.

Answer with ONLY a JSON object (no prose, no markdown fences):
{"files": {"<target path>": "<complete file content>"}, "notes": "<short implementation notes>"}
The "files" object must contain exactly the requested target paths and nothing else.
"""

MAX_REFUSAL_CHARS = 12_000
REFUSED_ANSWER_HEADING = "## Your last answer was refused: correct it, and do not send it again"
CODEGEN_ANSWER_INSTRUCTION = 'Answer with ONLY the JSON object {"files": {...}, "notes": "..."}.'


def _refused_answer(req: CodeGenRequest, limits: PromptLimits) -> str | None:
    if not req.refusal:
        return None
    files, _ = render_files(req.refused_files, limits.max_file_chars, limits.max_total_source_chars, label="answer")
    refusal = truncate(req.refusal, MAX_REFUSAL_CHARS, label="refusal")
    return f"{REFUSED_ANSWER_HEADING}\n{refusal}" + (f"\n\nThe refused files:\n{files}" if req.refused_files else "")


def build_codegen_prompt(req: CodeGenRequest, limits: PromptLimits = DEFAULT_LIMITS) -> Prompt:
    spec = req.spec
    headers, _ = render_files(req.headers, limits.max_context_file_chars, limits.max_total_context_chars, label="header")
    targets = "\n".join(f"- {t}" for t in req.targets) or "(none)"
    parts = [
        f"## Approved spec `{spec.spec_id}` v{spec.version}: {spec.title}\n"
        + fence(truncate(req.spec_yaml, limits.max_spec_chars, label="spec"), "yaml"),
        f"## Interface to implement\n{interface_summary(spec)}\nC standard: {spec.language.standard}; include "
        f"directories: {', '.join(spec.sources.include_dirs) or '(none)'}",
        "## Protected headers (read-only; #include them, do not copy or change them)\n" + headers,
        render_code_rules(req.code_rules),
        wp_note(spec, generation=True),
        "## Files to write (exactly these paths)\n" + targets,
        _refused_answer(req, limits),
        CODEGEN_ANSWER_INSTRUCTION,
    ]
    user = PART_SEPARATOR.join(part for part in parts if part)
    return finish_prompt(cpp_system(spec, "codegen", CODEGEN_SYSTEM), user, limits)
