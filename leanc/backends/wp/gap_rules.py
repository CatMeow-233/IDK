from __future__ import annotations

import re

from leanc.backends.cbmc.front_end_words import FRONT_END_WORD_RULE_ID
from leanc.backends.cbmc.symbol_names import SYMBOL_NAME_RULE_ID
from leanc.backends.wp.library_contracts import OTHER_CONTRACT, SILENT_ABOUT_ERRNO
from leanc.backends.wp.model_gaps import (
    ENUM_CONSTANT, ENUMS_READ_AS_ONE, OBJECT_SET_AGAIN, OVERRIDDEN_INITIALIZER, TYPE_INSIDE, WORD_OF_CLANG,
)
from leanc.rules.dropped_checks import DROPPED_CHECK
from leanc.rules.evaluation_order import UNFIXED_ORDER
from leanc.rules.frama_c_conversions import (
    CONDITIONAL_ASSIGNED, FLOAT_TO_NAMED_TYPE, LONG_TO_FLOAT, MAYBE_NAN_WIDENED, MEMSET_VALUE, ROUNDED_AFTER_THE_CHECK,
)
from leanc.rules.misread_annotations import (
    DOUBLY_ROUNDED_LITERAL, GUARDED_LOOP_ASSIGNS, LONG_AS_A_FLOAT, SIGN_OF_ZERO, XOR_WITH_A_CONSTANT,
)
from leanc.rules.rte_gaps import FROM_AN_ENUM, INTO_A_WIDER_UNSIGNED_TYPE, INTO_AN_ENUM, UNSIGNED_NEGATION
from leanc.rules.symbol_names import FILE_SCOPE_ASSEMBLY, OTHER_SYMBOL, WEAK_WITHOUT_A_DEFINITION
from leanc.rules.unmodelled_c import BIT_FIELD, HIDDEN_TYPE, MEMBER_POINTER, VOLATILE_DROPPED

__all__ = ["GAP_RULE_BY_PROBLEM", "MODEL_GAP_RULE", "gap_rule"]

MODEL_GAP_RULE = "model-gap"
GAP_RULE_BY_PROBLEM = {
    BIT_FIELD: "bit-field",
    HIDDEN_TYPE: "hidden-type",
    VOLATILE_DROPPED: "dropped-volatile",
    MEMBER_POINTER: "member-pointer",
    DROPPED_CHECK: "dropped-check",
    UNFIXED_ORDER: "unfixed-order",
    OTHER_SYMBOL: SYMBOL_NAME_RULE_ID,
    FILE_SCOPE_ASSEMBLY: SYMBOL_NAME_RULE_ID,
    WEAK_WITHOUT_A_DEFINITION: SYMBOL_NAME_RULE_ID,
    CONDITIONAL_ASSIGNED: "conditional-conversion",
    FLOAT_TO_NAMED_TYPE: "float-to-named-type",
    ROUNDED_AFTER_THE_CHECK: "late-rounding",
    LONG_TO_FLOAT: "long-to-float",
    MAYBE_NAN_WIDENED: "widened-nan",
    MEMSET_VALUE: "memset-value",
    UNSIGNED_NEGATION: "unsigned-negation",
    INTO_A_WIDER_UNSIGNED_TYPE: "widened-negative-value",
    INTO_AN_ENUM: "conversion-to-an-enum",
    FROM_AN_ENUM: "conversion-from-an-enum",
    DOUBLY_ROUNDED_LITERAL: "doubly-rounded-literal",
    LONG_AS_A_FLOAT: "long-as-a-float",
    GUARDED_LOOP_ASSIGNS: "guarded-loop-assigns",
    SIGN_OF_ZERO: "sign-of-zero",
    XOR_WITH_A_CONSTANT: "xor-with-a-constant",
    OVERRIDDEN_INITIALIZER: "overridden-initializer",
    OBJECT_SET_AGAIN: "object-set-again",
    WORD_OF_CLANG: FRONT_END_WORD_RULE_ID,
    ENUM_CONSTANT: "enum-constant",
    TYPE_INSIDE: "type-inside",
    ENUMS_READ_AS_ONE: "enums-read-as-one",
    OTHER_CONTRACT: "library-contract",
    SILENT_ABOUT_ERRNO: "errno-after-library-call",
}
PLACE_OF_A_NAME = "{}"
FIXED_TEXT_OF_RULE = [(max(text.split(PLACE_OF_A_NAME), key=len), rule) for text, rule in GAP_RULE_BY_PROBLEM.items()]
CATEGORY_OF_FRAMA_C_RE = re.compile(r"\[([\w:.-]+)\] ")


def gap_rule(problem: str) -> str:
    warning = CATEGORY_OF_FRAMA_C_RE.match(problem)
    if warning is not None:
        return warning[1]
    return next((rule for text, rule in FIXED_TEXT_OF_RULE if text in problem), MODEL_GAP_RULE)
