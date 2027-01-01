from __future__ import annotations

import re
from collections import Counter

from leanc.rules.acsl import find_annotations

GENERATED_PREFIX = "__gen_e_acsl_"
END_OF_A_FUNCTION_RE = re.compile(r"^(?=})", re.MULTILINE)
START_OF_A_FUNCTION = "\n{\n"
GENERATED_FUNCTION_RE = re.compile(rf"^\w[^;{{}}]*\b{GENERATED_PREFIX}\w+\([^;]*\)$", re.MULTILINE)
TEXT = r'''"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|/\*.*?\*/'''
TEXT_RE = re.compile(TEXT, re.DOTALL)
STATEMENT_RE = re.compile(rf"(?:{TEXT}|[^;{{}}])+", re.DOTALL)
PART_OF_E_ACSL_RE = re.compile(rf"(?!.*{GENERATED_PREFIX}\w+\().*(?:{GENERATED_PREFIX}|__e_acsl_assert\()", re.DOTALL)
BEFORE_A_BLOCK_OF_E_ACSL_RE = re.compile(rf"\{{\s*[a-z_][\w *]*\b{GENERATED_PREFIX}\w+\s*[;=\[]|;\s*else\s*\{{\s*{GENERATED_PREFIX}")
INEXACT_OPERATOR = r"(?<=[\w)]) (?=(?P<sum>[-+]\s)|(?:[*/%&|^]|<<|>>)\s(?!/\*|(?:const|volatile|restrict|__restrict)\b))"
INTEGERS = ("int", "long", "long long", "unsigned int", "unsigned long", "unsigned long long")
TYPEDEF_RE = re.compile(r"^typedef ([a-z_][\w ]*) (\w+);$", re.MULTILINE)
NAME_RE = re.compile(r"\\?\w+(?:(?:\.|->)\w+)*")
WORDS_BEFORE_AN_OPERAND = {"\\old", "\\at", "unsigned", "signed", "char", "short", "int", "long", "float", "double", "_Bool", "__int128"}
GENERATED_PART_OF_A_NAME_RE = re.compile(rf"^{GENERATED_PREFIX}|_\d+$")
OLD_VARIABLE_RE = re.compile(r"\\old\((\w+)\)")
SAVED_VALUE_RE = re.compile(rf"({GENERATED_PREFIX}at(?:_\d+)?) = ([^;]*);")
CLAUSE_RE = re.compile(r'\.pred_txt = "((?:[^"\\]|\\.)*)"')
EVALUATED_TWICE = "<==>"
ESCAPE_RE = re.compile(r"\\(.)")
EVALUATES_A_CLAUSE_RE = re.compile(r'\.kind = "(?!RTE")')
NEGATIVE_NUMBER_RE = re.compile(r"(?<!\))(?<!\)\()[-~]\(?\d")
LARGE_UNSIGNED_NUMBER_RE = re.compile(r"\b\d{10,}(?=U)")
STORED_RE = re.compile(r"__e_acsl_store_block(?=\(\(void \*\)\(& (\w+)\),)")
RESULT = "__retres"
NAMES_IN_A_CLAUSE = {RESULT: "\\result"}
DEFINITION_RE = re.compile(r"\s*(?:axiomatic|inductive|logic|predicate)\b")
ASSUMES_RE = re.compile(r"\bassumes\b[^;]*")
ROUNDED_RE = re.compile(r"\((?:float|double)\)\s*[(\d.]|[\d.]f\b")
LEAVES_OUT_A_CONDITION_RE = re.compile(r"\\exists\b[^;]*;(?:[^;]*&&[^;]*&&|(?:[^&;]*(?<!-)[<>]){3})")
MAY_WRAP_RE = re.compile(r"__gmpz_init_set_ui\([^;]*[\w)] [-+]\s")
WORDS_OF_EXACT_CODE = """\
#define leanc_zero ((__int128)0)
#define leanc_one ((__int128)1)
void __e_acsl_full_init(void *);
#define leanc_store_value(start, size) (__e_acsl_store_block(start, size), __e_acsl_full_init(start))
#define __gmpz_tdiv_q_2exp __gmpz_fdiv_q_2exp
#define __gmpz_get_ui leanc_get_ui
#define __gmpz_get_si leanc_get_si
"""


def _without_texts(code: str) -> str:
    return TEXT_RE.sub("", code)


class _GeneratedCode:
    def __init__(self, code: str):
        typedefs = TYPEDEF_RE.findall(code)
        self.functions = END_OF_A_FUNCTION_RE.split(code)
        self.definitions = [found.body for found in find_annotations(code) if DEFINITION_RE.match(found.body)]
        self.words = WORDS_BEFORE_AN_OPERAND | {name for _, name in typedefs}
        self.types = {name: name for name in INTEGERS}
        for spelled, name in typedefs:
            if spelled in self.types:
                self.types[name] = self.types[spelled]
        names = "|".join(self.types)
        cast = rf"(?<![\w)])\((?P<type>{names})\)"
        argument = rf",\s*\((?:{names})\){GENERATED_PREFIX}\w+(?=,)"
        self.cast_re = re.compile(cast)
        self.inexact_re = re.compile(rf"(?P<text>{TEXT}|{argument})|{cast}|{INEXACT_OPERATOR}", re.DOTALL)


class _Function:
    def __init__(self, code: _GeneratedCode, function: str):
        head, brace, self.body = function.partition(START_OF_A_FUNCTION)
        self.code, self.head = code, head + brace
        self.declared = _without_texts(head).rpartition(";")[2]
        self.is_generated = GENERATED_FUNCTION_RE.search(self.declared) is not None
        evaluated = "".join(_without_texts(part[0]) + ";" for part in STATEMENT_RE.finditer(self.body) if self.is_of_e_acsl(part))
        self.saved = dict(SAVED_VALUE_RE.findall(evaluated))
        conditions = ASSUMES_RE.findall(" ".join([*TEXT_RE.findall(head)[-1:], *TEXT_RE.findall(self.body)]))
        spelled = [ESCAPE_RE.sub(lambda found: found[1].replace("n", " "), clause) for clause in CLAUSE_RE.findall(self.body)]
        clauses = [OLD_VARIABLE_RE.sub(r"\1", clause) for clause in spelled]
        definitions = [] if EVALUATES_A_CLAUSE_RE.search(self.body) else code.definitions
        texts = [*definitions, *conditions, *clauses]
        self.written = self.casts(*texts)
        again = self.casts(*(text for text in texts if EVALUATED_TWICE in text))
        found = self.casts(evaluated)
        unmatched = {cast[0] for cast, times in self.written.items() if found[cast] not in (times, times + again[cast])}
        self.unsure = unmatched & {cast[0] for cast in found}
        written = " ".join(texts)
        numbers_nobody_wrote = [number for number in LARGE_UNSIGNED_NUMBER_RE.findall(evaluated) if number not in written]
        self.is_doubtful = bool(self.unsure) or bool(numbers_nobody_wrote and NEGATIVE_NUMBER_RE.search(written))

    def is_of_e_acsl(self, part: re.Match) -> bool:
        is_evaluation = PART_OF_E_ACSL_RE.match(_without_texts(part[0])) or BEFORE_A_BLOCK_OF_E_ACSL_RE.match(part.string, part.end())
        return self.is_generated or is_evaluation is not None

    def operand(self, code: str, start: int = 0) -> str:
        path = next((word[0] for word in NAME_RE.finditer(code, start) if word[0] not in self.code.words), "")
        name, dot, member = path.replace("->", ".").partition(".")
        own_name = NAMES_IN_A_CLAUSE.get(name) or GENERATED_PART_OF_A_NAME_RE.sub("", name)
        return (self.operand(self.saved[name]) if name in self.saved else own_name) + dot + member

    def cast(self, found: re.Match) -> tuple[str, str]:
        return self.code.types[found["type"]], self.operand(found.string, found.end())

    def casts(self, *texts: str) -> Counter[tuple[str, str]]:
        return Counter(self.cast(found) for text in texts for found in self.code.cast_re.finditer(text))

    def exact(self) -> str:
        values = f"{self.declared} {RESULT}" if self.is_generated else self.declared

        def exact_part(found: re.Match) -> str:
            if found["type"] is None:
                return found["text"] or (" + leanc_zero " if found["sum"] else " * leanc_one ")
            cast = self.cast(found)
            return found[0] if cast in self.written or cast[0] in self.unsure else "(__int128)"

        def exact_statement(part: re.Match) -> str:
            return self.code.inexact_re.sub(exact_part, part[0]) if self.is_of_e_acsl(part) else part[0]

        def stored(found: re.Match) -> str:
            return "leanc_store_value" if re.search(rf"\b{found[1]}\b", values) else found[0]

        return self.head + STORED_RE.sub(stored, STATEMENT_RE.sub(exact_statement, self.body))


def with_exact_arithmetic(text: str) -> str:
    code = _GeneratedCode(text)
    return WORDS_OF_EXACT_CODE + "".join(_Function(code, function).exact() for function in code.functions)


def may_be_misread(text: str, lines_with_warnings: set[int], clauses: list[str], file: str, line: str) -> bool:
    code = _GeneratedCode(text)
    definitions = [*code.definitions, *(found.body for found in find_annotations(text) if ASSUMES_RE.search(found.body))]
    if any(map(ROUNDED_RE.search, definitions)) or any(map(LEAVES_OUT_A_CONDITION_RE.search, [*definitions, *clauses])):
        return True
    last = 1
    for function in code.functions:
        first, last = last, last + function.count("\n")
        holds_the_clause = f'.file = "{file}";' in function and f".line = {line};" in function
        if not holds_the_clause and not GENERATED_FUNCTION_RE.search(function):
            continue
        may_wrap = not EVALUATES_A_CLAUSE_RE.search(function) and MAY_WRAP_RE.search(function)
        if may_wrap or _Function(code, function).is_doubtful or any(first <= warned <= last for warned in lines_with_warnings):
            return True
    return False
