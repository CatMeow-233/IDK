from __future__ import annotations

import os
import re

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
INT_OR_UNSIGNED = r"(?:enum \w+ \((?:unsigned )?int\)|(?:unsigned )?int)"
HARMLESS_TEXTS = {
    "kernel:attrs": re.compile(r"unexpected statement attribute (?:hot|cold)"),
    "kernel:typing:variadic": re.compile(
        rf"Incorrect type for argument \d+\. The argument will be cast from {INT_OR_UNSIGNED} to {INT_OR_UNSIGNED}\."
        r"|Possible portability issues with enum type for argument \d+ \(use -no-variadic-strict to avoid this warning\)\."
    ),
}
WP_KEY = "wp"
LEANC_CORRECTIONS = "leanc: "
MESSAGES_ABOUT_AN_UNKNOWN_VALUE_OR_EFFECT = (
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
ADDRESSED_PARAMETER = r"&\w+_in_memory_\d+"
ADDRESSED_PARAMETERS = rf"(?:{ADDRESSED_PARAMETER}|\{{{ADDRESSED_PARAMETER}(?:, {ADDRESSED_PARAMETER})+\}})"
ONE_PLACE = r"(?:[^;,{}]+|\{[^{}]*\})"
APART_FROM_ADDRESSED_PARAMETERS_RE = re.compile(
    r"Memory model hypotheses for function '\w+': /\*@ behavior \w+:"
    rf"(?: ensures \\separated\( ?(?:{ADDRESSED_PARAMETERS}, )*+{ONE_PLACE}(?:, {ADDRESSED_PARAMETERS})*+ ?\);)+ \*/ .*"
)
UNREADABLE_CAST = "Cast with incompatible pointers types"
UNION_KEY = "wp:union"
UNDEFINED_LOGIC_TEXT = "interpreted as reads nothing"
ASSUMED_SEPARATION = "Memory model hypotheses for function "
WHAT_TO_DO = {
    UNREADABLE_CAST: "WP takes an unknown address for this pointer, so it loses what a called function writes through it "
    "and drops an annotation that needs it; use the object through its declared type, without a conversion to another "
    "pointer type",
    ASSUMED_SEPARATION: "WP assumes this and checks it at no call; give the static variable it names a name that no other "
    "variable of the project has",
    UNION_KEY: "WP does not model that the members of a union share memory; use a struct with one member for each value",
    UNDEFINED_LOGIC_TEXT: "give the logic function or predicate a reads clause or a definition in the protected header",
}
RULE_OF_A_WARNING = {
    UNREADABLE_CAST: "unreadable-cast",
    ASSUMED_SEPARATION: "assumed-separation",
    UNION_KEY: "union-members",
    UNDEFINED_LOGIC_TEXT: "undefined-logic",
}
FRAMA_C_WARNING_RULE_ID = "frama-c-warning"
OTHER_WARNING = "a warning that Lean C does not know to be harmless; change the code it is about"

_WARNING_RE = re.compile(r"^\[(?P<key>[\w:.-]+)\] (?:(?P<file>.+?):(?P<line>\d+): )?Warning: (?P<text>.*)$")


def _is_harmless(key: str, text: str) -> bool:
    if key in HARMLESS_TEXTS:
        return HARMLESS_TEXTS[key].fullmatch(text) is not None
    if key == WP_KEY:
        return text.startswith(HARMLESS_WP_MESSAGES) or APART_FROM_ADDRESSED_PARAMETERS_RE.fullmatch(text) is not None
    return key in HARMLESS_WARNING_KEYS


def warning_gap(warning: str) -> ModelGap | None:
    parts = _WARNING_RE.match(warning)
    if warning in SKIPPED_RTE_GUARDS or (parts and _is_harmless(parts["key"], parts["text"])):
        return None
    if parts is None:
        return ModelGap(None, None, f"{warning}: {OTHER_WARNING}", FRAMA_C_WARNING_RULE_ID)
    line = int(parts["line"]) if parts["line"] else None
    file = os.path.normpath(parts["file"]) if parts["file"] else None
    if parts["key"] == WP_KEY and parts["text"].startswith(LEANC_CORRECTIONS):
        return ModelGap(file, line, parts["text"].removeprefix(LEANC_CORRECTIONS), rule_id="wp-correction")
    known = next((sign for sign in WHAT_TO_DO if sign == parts["key"] or sign in parts["text"]), None)
    advice, rule_id = (OTHER_WARNING, parts["key"]) if known is None else (WHAT_TO_DO[known], RULE_OF_A_WARNING[known])
    return ModelGap(file, line, f"[{parts['key']}] {parts['text'].rstrip('.')}: {advice}", rule_id)
