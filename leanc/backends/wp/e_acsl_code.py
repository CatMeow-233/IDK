from __future__ import annotations

import re

from leanc.rules.acsl import find_annotations

GENERATED_PREFIX = "__gen_e_acsl_"
END_OF_A_FUNCTION_RE = re.compile(r"^(?=})", re.MULTILINE)
START_OF_A_FUNCTION = "\n{\n"
GENERATED_FUNCTION_RE = re.compile(rf"^\w[^;{{}}]*\b{GENERATED_PREFIX}\w+\([^;]*\)$", re.MULTILINE)
TEXT = r'''"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|/\*.*?\*/'''
TEXT_RE = re.compile(TEXT, re.DOTALL)
STATEMENT_RE = re.compile(rf"(?:{TEXT}|[^;{{}}])+", re.DOTALL)
PART_OF_E_ACSL_RE = re.compile(rf"(?!.*{GENERATED_PREFIX}\w+\().*(?:{GENERATED_PREFIX}|__e_acsl_assert\()", re.DOTALL)
CAST = r"(?<![\w)])\((?:unsigned )?(?:int|long|long long)\)"
UNSIGNED_CAST_RE = re.compile(r"\(unsigned (?:int|long|long long)\)")
INEXACT_RE = re.compile(rf"(?P<text>{TEXT})|(?P<cast>{CAST})|(?<=[\w)]) (?=(?:[*/%&|^]|<<|>>)\s(?!/\*))", re.DOTALL)
STORED_RE = re.compile(r"__e_acsl_store_block(?=\(\(void \*\)\(& (\w+)\),)")
RESULT = "__retres"
DEFINITION_RE = re.compile(r"\s*(?:axiomatic|inductive|logic|predicate)\b")
ASSUMES_RE = re.compile(r"\bassumes\b")
ROUNDED_RE = re.compile(r"\((?:float|double)\)\s*[(\d.]|[\d.]f\b")
LEAVES_OUT_A_CONDITION_RE = re.compile(r"\\exists\b[^;]*;(?:[^;]*&&[^;]*&&|(?:[^&;]*(?<!-)[<>]){3})")
MAY_WRAP_RE = re.compile(r"__gmpz_init_set_ui\([^;]*[\w)] [-+]\s")
WORDS_OF_EXACT_CODE = """\
#define leanc_one ((__int128)1)
void __e_acsl_full_init(void *);
#define leanc_store_value(start, size) (__e_acsl_store_block(start, size), __e_acsl_full_init(start))
#define __gmpz_tdiv_q_2exp __gmpz_fdiv_q_2exp
"""


def _without_texts(code: str) -> str:
    return TEXT_RE.sub("", code)


def _exact_function(function: str, definitions: str) -> str:
    def exact(found: re.Match) -> str:
        if found["cast"]:
            return found["cast"] if found["cast"] in written else "(__int128)"
        return found["text"] or " * leanc_one "

    def exact_statement(statement: re.Match) -> str:
        return INEXACT_RE.sub(exact, statement[0]) if is_generated or PART_OF_E_ACSL_RE.match(_without_texts(statement[0])) else statement[0]

    def stored(found: re.Match) -> str:
        return "leanc_store_value" if re.search(rf"\b{found[1]}\b", values) else found[0]

    head, brace, body = function.partition(START_OF_A_FUNCTION)
    declared = _without_texts(head).rpartition(";")[2]
    is_generated = GENERATED_FUNCTION_RE.search(declared) is not None
    values = f"{declared} {RESULT}" if is_generated else declared
    written = " ".join([definitions, *TEXT_RE.findall(function)])
    return head + brace + STORED_RE.sub(stored, STATEMENT_RE.sub(exact_statement, body))


def with_exact_arithmetic(code: str) -> str:
    definitions = " ".join(found.body for found in find_annotations(code) if DEFINITION_RE.match(found.body))
    return WORDS_OF_EXACT_CODE + "".join(_exact_function(function, definitions) for function in END_OF_A_FUNCTION_RE.split(code))


def may_be_misread(code: str, lines_with_warnings: set[int], clauses: list[str], file: str, line: str) -> bool:
    annotations = [found.body for found in find_annotations(code)]
    definitions = [body for body in annotations if DEFINITION_RE.match(body) or ASSUMES_RE.search(body)]
    read = [*definitions, *clauses]
    if any(map(ROUNDED_RE.search, definitions)) or any(LEAVES_OUT_A_CONDITION_RE.search(text) or UNSIGNED_CAST_RE.search(text) for text in read):
        return True
    last = 1
    for function in END_OF_A_FUNCTION_RE.split(code):
        first, last = last, last + function.count("\n")
        holds_the_clause = f'.file = "{file}";' in function and f".line = {line};" in function
        is_read = holds_the_clause or GENERATED_FUNCTION_RE.search(function)
        if is_read and (MAY_WRAP_RE.search(function) or any(first <= warned <= last for warned in lines_with_warnings)):
            return True
    return False
