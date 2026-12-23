from __future__ import annotations

import os
import re
from collections.abc import Callable

from leanc.backends.wp.console import SKIPPED_RTE_GUARDS
from leanc.backends.wp.model_gaps import ModelGap

HARMLESS_WARNING_KEYS = frozenset(
    {
        "kernel:CERT:EXP:46",
        "kernel:CERT:MSC:37",
        "kernel:annot:missing-spec",
        "kernel:asm:clobber",
        "kernel:parser:decimal-float",
        "kernel:parser:unsupported",
        "kernel:typing:implicit-conv-void-ptr",
        "kernel:typing:incompatible-pointer-types",
        "kernel:typing:incompatible-types-call",
        "kernel:typing:int-conversion",
        "wp:pedantic-assigns",
    }
)
WP_KEY = "wp"
UNREADABLE_CAST = "Cast with incompatible pointers types"
MESSAGES_ABOUT_AN_UNKNOWN_VALUE_OR_EFFECT = (
    UNREADABLE_CAST,
    "Missing assigns clause (assigns 'everything' instead)",
    "Missing 'calls' for ",
    "Allocation, initialization and danglingness not yet implemented",
    "\\valid_function not yet implemented",
    "\\aligned not yet implemented",
)
MESSAGES_ABOUT_THE_CLAUSES_IN_USE = (
    "No default assigns clause, using ",
    "Missing terminates clause on call to ",
    "Missing decreases clause on recursive function ",
    "Unknown callee, considering non-terminating call",
    "Loop variant is always trivially verified ",
)
FAILED_SMOKE_TEST = "Failed smoke-test"
HARMLESS_WP_MESSAGES = (*MESSAGES_ABOUT_AN_UNKNOWN_VALUE_OR_EFFECT, *MESSAGES_ABOUT_THE_CLAUSES_IN_USE, FAILED_SMOKE_TEST)
UNION_KEY = "wp:union"
UNDEFINED_LOGIC_TEXT = "interpreted as reads nothing"
ASSUMED_SEPARATION = "Memory model hypotheses for function "
WHAT_TO_DO = {
    UNREADABLE_CAST: "WP drops the annotation it cannot read, so no smoke test can show that a contract with it "
    "contradicts itself; write it without the cast, through the declared type of the object",
    ASSUMED_SEPARATION: "WP assumes this and checks it at no call; give the static variable it names a name that no other "
    "variable of the project has",
    UNION_KEY: "WP does not model that the members of a union share memory; use a struct with one member for each value",
    UNDEFINED_LOGIC_TEXT: "give the logic function or predicate a reads clause or a definition in the protected header",
}
OTHER_WARNING = "a warning that Lean C does not know to be harmless; change the code it is about"

_WARNING_RE = re.compile(r"^\[(?P<key>[\w:.-]+)\] (?:(?P<file>.+?):(?P<line>\d+): )?Warning: (?P<text>.*)$")


def _is_harmless(key: str, text: str) -> bool:
    return key in HARMLESS_WARNING_KEYS or (key == WP_KEY and text.startswith(HARMLESS_WP_MESSAGES))


def warning_gap(warning: str, is_annotated: Callable[[str, int], bool]) -> ModelGap | None:
    if warning in SKIPPED_RTE_GUARDS:
        return None
    parts = _WARNING_RE.match(warning)
    if parts is None:
        return ModelGap(None, None, f"{warning}: {OTHER_WARNING}")
    line = int(parts["line"]) if parts["line"] else None
    file = os.path.normpath(parts["file"]) if parts["file"] else None
    in_c_code = file is not None and not is_annotated(file, line)
    if _is_harmless(parts["key"], parts["text"]) and (in_c_code or not parts["text"].startswith(UNREADABLE_CAST)):
        return None
    advice = next((advice for sign, advice in WHAT_TO_DO.items() if sign == parts["key"] or sign in parts["text"]), OTHER_WARNING)
    return ModelGap(file, line, f"[{parts['key']}] {parts['text'].rstrip('.')}: {advice}")
