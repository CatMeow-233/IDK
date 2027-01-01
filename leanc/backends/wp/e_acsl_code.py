from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from leanc.rules.acsl import find_annotations

GENERATED_PREFIX = "__gen_e_acsl_"
END_OF_A_FUNCTION_RE = re.compile(r"^(?=})", re.MULTILINE)
START_OF_A_FUNCTION = "\n{\n"
GENERATED_FUNCTION_RE = re.compile(rf"^\w[^;{{}}]*\b{GENERATED_PREFIX}\w+\([^;]*\)$", re.MULTILINE)
TEXT = r'''"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|/\*.*?\*/'''
TEXT_RE = re.compile(TEXT, re.DOTALL)
STATEMENT_RE = re.compile(rf"(?:{TEXT}|[^;{{}}])+", re.DOTALL)
PART_OF_E_ACSL_RE = re.compile(
    rf"(?!.*{GENERATED_PREFIX}\w+\().*(?:{GENERATED_PREFIX}|__e_acsl_assert\()|\s*{GENERATED_PREFIX}\w+(?: = |\(& {GENERATED_PREFIX})", re.DOTALL
)
BEFORE_A_BLOCK_OF_E_ACSL_RE = re.compile(rf"\{{\s*[a-z_][\w *]*\b{GENERATED_PREFIX}\w+\s*[;=\[]|;\s*else\s*\{{\s*{GENERATED_PREFIX}")
EXACT_OPERANDS = {"sum": " + leanc_zero", "factor": " * leanc_one", "minus": "- leanc_one *", "complement": "~ (__int128)"}
INEXACT_OPERATOR = (
    r"(?P<sum>(?<=[\w)])(?= [-+]\s))|(?P<factor>(?<=[\w)])(?= (?:[*/%&|^]|<<|>>)\s(?!/\*|(?:const|volatile|restrict|__restrict)\b)))"
    r"|(?P<minus>(?<![\w)] )-(?= ))|(?P<complement>~ )"
)
INTEGERS = ("int", "long", "long long", "unsigned int", "unsigned long", "unsigned long long")
TYPEDEF_RE = re.compile(r"^typedef ([a-z_][\w ]*) (\w+);$", re.MULTILINE)
NAME_RE = re.compile(r"\\?\w+(?:(?:\.|->)\w+)*")
WORDS_BEFORE_AN_OPERAND = {"\\old", "\\at", "unsigned", "signed", "char", "short", "int", "long", "float", "double", "_Bool", "__int128"}
GENERATED_PART_OF_A_NAME_RE = re.compile(rf"^{GENERATED_PREFIX}|_\d+$")
OLD_VARIABLE_RE = re.compile(r"\\old\((\w+)\)")
SAVED_VALUE_RE = re.compile(rf"({GENERATED_PREFIX}at(?:_\d+)?) = ([^;]*);")
PARAMETERS_RE = re.compile(rf"(?<={GENERATED_PREFIX})(\w+?)(?:_\d+)?\([^;{{]*")
DECLARATION_RE = re.compile(rf"(?:^|(?<=;))[\w\s*]+{GENERATED_PREFIX}\w+;")
SAVED_NAME_RE = re.compile(rf"{GENERATED_PREFIX}at(?:_\d+)?\b")
CLAUSE_RE = re.compile(r'\.pred_txt = "((?:[^"\\]|\\.)*)"')
EVALUATED_TWICE_RE = re.compile(r".*<==>.*|(?<![-<>])[<>]=?[^<>&|=]*(?=[<>]=?)", re.DOTALL)
TYPES_OF_LARGE_NUMBERS = {"__gmpz_init_set_si": "long", "__gmpz_init_set_ui": "unsigned long"}
ESCAPE_RE = re.compile(r"\\(.)")
EVALUATES_A_CLAUSE_RE = re.compile(r'\.kind = "(?!RTE")')
EVALUATION_RE = re.compile(rf".*?{EVALUATES_A_CLAUSE_RE.pattern}.*?__e_acsl_assert\([^;]*;|.+", re.DOTALL)
CHOOSES_A_BEHAVIOR = "__e_acsl_contract_set_behavior_assumes("
CHECKS_AN_INPUT = '.kind = "Precondition"'
NEGATIVE_NUMBER_RE = re.compile(r"(?<!\))(?<!\)\()[-~]\(?\d")
LARGE_UNSIGNED_NUMBER_RE = re.compile(r"\b\d{10,}(?=U)")
RETURNS_A_POINTER_RE = re.compile(r"__e_acsl_mpz_t (\w+);.*\breturn \1;", re.DOTALL)
STORED_RE = re.compile(r"__e_acsl_store_block(?=\(\(void \*\)\(& (\w+)\),)")
RESULT = "__retres"
NARROW_NAME = rf"{RESULT}|{GENERATED_PREFIX}if(?:_\d+)?"
NARROWED_RE = re.compile(rf"(\b({NARROW_NAME}|{'|'.join(TYPES_OF_LARGE_NUMBERS)})(?: = |\(\*?\w+,\s*))(.*)", re.DOTALL)
NAMES_IN_A_CLAUSE = {RESULT: "\\result"}
DEFINED_NAME_RE = re.compile(r"\b(?:logic|predicate)\b[^=;(]*?(\w+)(?:{[^}]*})?\(")
DEFINITION_RE = re.compile(r"\s*(?:axiomatic|inductive|logic|predicate)\b")
ASSUMES_RE = re.compile(r"\bassumes\b[^;]*")
ROUNDED_RE = re.compile(r"\((?:float|double)\)\s*[(\d.]|[\d.]f\b")
LEAVES_OUT_A_CONDITION_RE = re.compile(r"\\exists\b[^;]*;(?:[^;]*&&[^;]*&&|(?:[^&;]*(?<!-)[<>]){3})")
WORDS_OF_EXACT_CODE = r"""
#define leanc_zero ((__int128)0)
#define leanc_one ((__int128)1)
#define leanc_fits(type, value) \
    ({ __int128 leanc_value = (value); if ((type)leanc_value != leanc_value) __e_acsl_sound_verdict = 0; (type)leanc_value; })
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
        self.logic_functions = set(DEFINED_NAME_RE.findall(" ".join(self.definitions)))
        self.words = WORDS_BEFORE_AN_OPERAND | {name for _, name in typedefs}
        self.types = {name: name for name in INTEGERS}
        for spelled, name in typedefs:
            if spelled in self.types:
                self.types[name] = self.types[spelled]
        names = "|".join(self.types)
        cast = rf"(?<![\w)])\((?P<type>{names})\)"
        self.cast_re = re.compile(cast)
        self.parameter_re = re.compile(rf"\b(?:{names}) (?=\w+[,)])")
        self.narrow_re = re.compile(rf"\b({names}) ({NARROW_NAME})\b")
        self.narrow_type_re = re.compile(rf"\b(?:{names}) (?={GENERATED_PREFIX}at(?:_\d+)?;)")
        self.inexact_re = re.compile(rf"(?P<text>{TEXT})|{cast}|{INEXACT_OPERATOR}", re.DOTALL)


@dataclass(frozen=True)
class _Evaluation:
    text: str
    clauses: list[str]
    written: Counter[tuple[str, str]]
    unsure: set[str]
    is_doubtful: bool

    def keeps(self, cast: tuple[str, str]) -> bool:
        return cast in self.written or cast[0] in self.unsure


class _Function:
    def __init__(self, code: _GeneratedCode, function: str):
        head, brace, body = function.partition(START_OF_A_FUNCTION)
        self.code, self.head = code, head + brace
        self.declared = _without_texts(head).rpartition(";")[2]
        self.is_generated = GENERATED_FUNCTION_RE.search(self.declared) is not None
        self.evaluates_a_clause = EVALUATES_A_CLAUSE_RE.search(body) is not None
        self.conditions = ASSUMES_RE.findall(" ".join([*TEXT_RE.findall(head)[-1:], *TEXT_RE.findall(body)]))
        self.saved = dict(SAVED_VALUE_RE.findall(self.statements(body)))
        self.evaluations = [self.evaluation(found[0]) for found in EVALUATION_RE.finditer(body)]

    def is_of_e_acsl(self, part: re.Match) -> bool:
        is_evaluation = PART_OF_E_ACSL_RE.match(_without_texts(part[0])) or BEFORE_A_BLOCK_OF_E_ACSL_RE.match(part.string, part.end())
        return self.is_generated or is_evaluation is not None

    def statements(self, body: str) -> str:
        return "".join(_without_texts(part[0]) + ";" for part in STATEMENT_RE.finditer(body) if self.is_of_e_acsl(part))

    def evaluation(self, text: str) -> _Evaluation:
        clauses = [ESCAPE_RE.sub(lambda found: found[1].replace("n", " "), clause) for clause in CLAUSE_RE.findall(text)]
        conditions = self.conditions if CHOOSES_A_BEHAVIOR in text else []
        texts = [*([] if self.evaluates_a_clause else self.code.definitions), *conditions, *(OLD_VARIABLE_RE.sub(r"\1", clause) for clause in clauses)]
        written = self.casts(*texts)
        again = self.casts(*(part for text in texts for part in EVALUATED_TWICE_RE.findall(text)))
        statements = DECLARATION_RE.sub("", SAVED_VALUE_RE.sub("", self.statements(text)))
        statements += ";".join(self.saved.get(name, "") for name in sorted(set(SAVED_NAME_RE.findall(statements))))
        found = self.casts(statements)
        unmatched = {cast[0] for cast, times in written.items() if found[cast] not in (times, times + again[cast]) or (cast[0], "") in found}
        unsure = unmatched & {cast[0] for cast in found}
        spelled = " ".join(texts)
        numbers_nobody_wrote = [number for number in LARGE_UNSIGNED_NUMBER_RE.findall(statements) if number not in spelled]
        return _Evaluation(text, clauses, written, unsure, bool(unsure or numbers_nobody_wrote and NEGATIVE_NUMBER_RE.search(spelled)))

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
        narrow_types = {name: spelled for evaluation in self.evaluations for spelled, name in self.code.narrow_re.findall(evaluation.text)}

        def exact_statement(part: re.Match, evaluation: _Evaluation) -> str:
            readers = self.evaluations if SAVED_VALUE_RE.search(part[0] + ";") else [evaluation]

            def exact_part(found: re.Match) -> str:
                if found["type"] is None:
                    return EXACT_OPERANDS.get(found.lastgroup, found[0])
                return found[0] if any(reader.keeps(self.cast(found)) for reader in readers) else "(__int128)"

            return NARROWED_RE.sub(checked, self.code.inexact_re.sub(exact_part, part[0])) if self.is_of_e_acsl(part) else part[0]

        def checked(found: re.Match) -> str:
            narrow_type = TYPES_OF_LARGE_NUMBERS.get(found[2]) or narrow_types.get(found[2])
            return f"{found[1]}leanc_fits({narrow_type}, {found[3]})" if narrow_type else found[0]

        def stored(found: re.Match) -> str:
            return "leanc_store_value" if re.search(rf"\b{found[1]}\b", values) else found[0]

        exact = (STATEMENT_RE.sub(lambda part: exact_statement(part, evaluation), evaluation.text) for evaluation in self.evaluations)
        return self.head + STORED_RE.sub(stored, self.code.narrow_type_re.sub("__int128 ", "".join(exact)))


def with_exact_arithmetic(text: str) -> str:
    code = _GeneratedCode(text)
    exact = "".join(_Function(code, function).exact() for function in code.functions)

    def with_wide_parameters(found: re.Match) -> str:
        return code.parameter_re.sub("__int128 ", found[0]) if found[1] in code.logic_functions else found[0]

    return WORDS_OF_EXACT_CODE + PARAMETERS_RE.sub(with_wide_parameters, exact)


def may_be_misread(text: str, clauses: list[str]) -> bool:
    code = _GeneratedCode(text)
    definitions = [*code.definitions, *(found.body for found in find_annotations(text) if ASSUMES_RE.search(found.body))]
    if any(map(ROUNDED_RE.search, definitions)) or any(map(LEAVES_OUT_A_CONDITION_RE.search, [*definitions, *clauses])):
        return True
    for function in code.functions:
        read = _Function(code, function)
        for evaluation in read.evaluations:
            decides_what_counts = CHECKS_AN_INPUT in evaluation.text or CHOOSES_A_BEHAVIOR in evaluation.text or not read.evaluates_a_clause
            if evaluation.is_doubtful and (decides_what_counts or not {*clauses}.isdisjoint(evaluation.clauses)):
                return True
    return any(map(RETURNS_A_POINTER_RE.search, code.functions))
