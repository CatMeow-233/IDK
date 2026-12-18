from __future__ import annotations

import re
from collections.abc import Mapping

from leanc.backends.cbmc.argv import compile_translation
from leanc.backends.cbmc.compile_flags import C89_MODE, CBMC_DEFAULT_MODE
from leanc.backends.cbmc.symbol_table import CPROVER_PREFIX
from leanc.lang.c_lexer import CSource
from leanc.rules.preprocessor import origin_lines
from leanc.specs.model import Spec

__all__ = [
    "ATTRIBUTE_NAME_WORDS",
    "CBMC_DROPPED_WORDS",
    "CBMC_FORMAT_WORDS",
    "CBMC_KEYWORD_WORDS",
    "GNU89_NAME_WORDS",
    "STRICT_STANDARD_NAME_WORDS",
    "WORD_RULE",
    "cbmc_only_word_problems",
    "compiler_names_for",
    "gcc_names_for",
]

CBMC_KEYWORD_WORDS = frozenset(
    {
        "__CPROVER_Float128",
        "__CPROVER_Float64x",
        "__CPROVER_Float80",
        "__CPROVER_ID",
        "__CPROVER_array_of",
        "__CPROVER_assigns",
        "__CPROVER_atomic",
        "__CPROVER_bitvector",
        "__CPROVER_bool",
        "__CPROVER_catch",
        "__CPROVER_decreases",
        "__CPROVER_ensures",
        "__CPROVER_exists",
        "__CPROVER_finally",
        "__CPROVER_fixedbv",
        "__CPROVER_floatbv",
        "__CPROVER_forall",
        "__CPROVER_frees",
        "__CPROVER_loop_invariant",
        "__CPROVER_requires",
        "__CPROVER_thread_local",
        "__CPROVER_throw",
        "__CPROVER_try",
        "__declspec",
        "_declspec",
        "__offsetof__",
        "offsetof",
    }
)
CBMC_DROPPED_WORDS = frozenset(
    {
        "__aligned",
        "__aligned__",
        "__cdecl",
        "__cdecl__",
        "__clrcall",
        "__fastcall",
        "__stdcall",
        "__thiscall",
        "__vectorcall",
        "__w64",
        "_cdecl",
        "_fastcall",
        "_stdcall",
    }
)
CBMC_FORMAT_WORDS = frozenset(
    {
        "_Complex",
        "_Decimal128",
        "_Decimal32",
        "_Decimal64",
        "_Float128x",
        "_Float32x",
        "_Float64x",
        "__bf16",
        "__complex",
        "__complex__",
        "__float80",
    }
)
GNU89_NAME_WORDS = frozenset({"restrict"})
STRICT_STANDARD_NAME_WORDS = frozenset({"asm", "typeof"})
GNU_STANDARD_PREFIX = "gnu"
ATTRIBUTE_NAME_WORDS = frozenset({"__aligned", "__aligned__"})
ATTRIBUTE_NAME_PREDECESSORS = ("(", ",")
ATTRIBUTE_HEAD_WINDOW = 64
CALL_OPEN = "("
WORD_RULE = (
    "holds words that CBMC 5.95.1 reads as keywords or drops without a message where the compilers and a reader see "
    "ordinary names (a declaration using one has no type or no name for CBMC, which then types it int or leaves it "
    "out), type words whose size, alignment or precision CBMC takes differently from the compilers "
    f"({', '.join(sorted(CBMC_FORMAT_WORDS))}; glibc declares _Float32x and _Float64x functions under _GNU_SOURCE, "
    f"<immintrin.h> uses __bf16), or a {CPROVER_PREFIX} name that is not called; no inductive verdict is possible "
    f"(rename the names, do without the types; of the {CPROVER_PREFIX} names only calls of built-in functions are "
    "accepted)"
)
_WORD_RE = re.compile(r"(?<![\w$])[A-Za-z_]\w*(?![\w$])")
_CALL_RE = re.compile(r"\s*\(")
_ATTRIBUTE_HEAD_RE = re.compile(r"(?<![\w$])__attribute(?:__)?\s*\(\s*$")
_CLOSING_BRACKETS = ")]}"
_OPENING_BRACKETS = "([{"


def gcc_names_for(spec: Spec) -> frozenset[str]:
    mode = compile_translation(spec).standard_mode
    flag = mode.flag if mode else CBMC_DEFAULT_MODE
    return GNU89_NAME_WORDS if flag == C89_MODE else frozenset()


def compiler_names_for(spec: Spec) -> frozenset[str]:
    built_in_a_gnu_standard = compile_translation(spec).standard.startswith(GNU_STANDARD_PREFIX)
    strict_names = frozenset() if built_in_a_gnu_standard else STRICT_STANDARD_NAME_WORDS
    return gcc_names_for(spec) | strict_names


def _enclosing_open(code: str, opening_of: Mapping[int, int], offset: int) -> int | None:
    position = offset - 1
    while position >= 0:
        char = code[position]
        if char in _CLOSING_BRACKETS and position in opening_of:
            position = opening_of[position] - 1
            continue
        if char in _OPENING_BRACKETS:
            return position
        position -= 1
    return None


def _previous_code_char(code: str, offset: int) -> str | None:
    position = offset - 1
    while position >= 0 and code[position].isspace():
        position -= 1
    return code[position] if position >= 0 else None


def _names_an_attribute(code: str, opening_of: Mapping[int, int], offset: int) -> bool:
    if _previous_code_char(code, offset) not in ATTRIBUTE_NAME_PREDECESSORS:
        return False
    inner = _enclosing_open(code, opening_of, offset)
    if inner is None or code[inner] != CALL_OPEN:
        return False
    return _ATTRIBUTE_HEAD_RE.search(code, max(0, inner - ATTRIBUTE_HEAD_WINDOW), inner) is not None


def cbmc_only_word_problems(pp: str, mode_names: frozenset[str]) -> list[str]:
    source = CSource(pp)
    code = source.code_nodirectives
    opening_of = {closing: opening for opening, closing in source.pairs_nodirectives.items()}
    origins = origin_lines(pp)
    rejected = CBMC_KEYWORD_WORDS | CBMC_DROPPED_WORDS | CBMC_FORMAT_WORDS | mode_names
    problems = []
    for match in _WORD_RE.finditer(code):
        word = match.group()
        if word in rejected:
            if word in ATTRIBUTE_NAME_WORDS and _names_an_attribute(code, opening_of, match.start()):
                continue
        elif not word.startswith(CPROVER_PREFIX) or _CALL_RE.match(code, match.end()):
            continue
        index = source.line_of(match.start()) - 1
        origin = origins[index] if 0 <= index < len(origins) else None
        where = f"{origin.file}:{origin.line}" if origin else "?"
        problems.append(f"{where}: {word}")
    return problems
