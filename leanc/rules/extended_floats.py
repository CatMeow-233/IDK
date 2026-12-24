from __future__ import annotations

import re
from collections.abc import Iterator
from typing import NamedTuple

from leanc.rules.c_text import FLOAT_CONSTANT, UNREADABLE_LIST, WORD_RE, LineSpan, blanked, group_spans, without_groups

__all__ = [
    "COMPLEX_TYPE_WORDS",
    "EXTENDED_FLOAT_BUILTINS",
    "GCC_DOUBLE_LIMITS",
    "ExtendedFloatUse",
    "extended_float_uses",
    "mentions_an_extended_float",
]

COMPLEX_TYPE_WORDS = frozenset({"_Complex", "__complex", "__complex__"})
EXTENDED_FLOAT_BUILTINS = frozenset(
    f"__builtin_{name}"
    for name in (
        "acoshl acosl asinhl asinl atan2l atanhl atanl canonicalizel cbrtl ceill copysignl coshl cosl erfcl erfl exp10l "
        "exp2l expl expm1l fabsl fdiml floorl fmal fmaxl fminl fmodl frexpl huge_vall hypotl ilogbl infl ldexpl lgammal "
        "llrintl llroundl log10l log1pl log2l logbl logl lrintl lroundl modfl nanl nansl nearbyintl nextafterl "
        "nexttoward nexttowardf nexttowardl powil powl remainderl remquol rintl roundevenl roundl scalblnl scalbnl "
        "signbitl sinhl sinl sqrtl tanhl tanl tgammal truncl"
    ).split()
) | frozenset(
    f"__builtin_{name}{suffix}"
    for name in (
        "cabs cacos cacosh carg casin casinh catan catanh ccos ccosh cexp cimag clog conj cpow cproj creal csin csinh "
        "csqrt ctan ctanh"
    ).split()
    for suffix in ("", "f", "l")
)
GCC_DOUBLE_LIMITS = (
    "((double)1.79769313486231570814527423731704357e+308L)",
    "((double)2.22507385850720138309023271733240406e-308L)",
    "((double)2.22044604925031308084726333618164062e-16L)",
    "((double)4.94065645841246544176568792868221372e-324L)",
)
LONG_DOUBLE = "computed as x87 extended in the build and as IEEE binary128 by CBMC"
EXTENDED_FLOAT_BUILTIN = "a built-in function whose type holds long double or a complex type, which CBMC computes differently from clang"
COMPLEX = "of a complex type, which CBMC aligns and computes differently from clang"
_DIRECTIVE_LINE_RE = re.compile(r"(^[^\S\n]*#[^\n]*)\n", re.MULTILINE)
_SPECIFIER_RUN_RE = re.compile(r"[^;{}(),=*:?#]+")
_LONG_RE = re.compile(r"\blong\b")
_DOUBLE_RE = re.compile(r"\bdouble\b")
_MEASURED_TYPE_RE = re.compile(
    r"(?<![\w$])(?:sizeof|_Alignof|alignof|__alignof(?:__)?|_Alignas|alignas)\s*\(\s*long\s+double\s*\)"
)
_GROUPED_SPECIFIER_RE = re.compile(r"(?<![\w$])(?:__attribute(?:__)?|_Alignas|alignas)(?=\s*\()")
_LONG_DOUBLE_CONSTANT_RE = re.compile(rf"{FLOAT_CONSTANT}[lL](?![\w.])")
_NUMBER_RE = re.compile(r"(?<![\w.])\.?\d(?:[eEpP][+-]|[\w.])*+")
_IMAGINARY_UNIT_RE = re.compile(r"[iIjJ]")


class ExtendedFloatUse(NamedTuple):
    word: str
    what: str
    offset: int


def _long_double_offsets(code: str) -> Iterator[int]:
    for run in _SPECIFIER_RUN_RE.finditer(_DIRECTIVE_LINE_RE.sub(r"\1;", code)):
        double = _DOUBLE_RE.search(run.group())
        if double is not None and _LONG_RE.search(run.group()) is not None:
            yield run.start() + double.start()


def _long_double_types(code: str, unreadable: list[LineSpan]) -> Iterator[ExtendedFloatUse]:
    measured = _MEASURED_TYPE_RE.sub(blanked, code)
    groups = list(group_spans(measured, _GROUPED_SPECIFIER_RE, unreadable))
    yield from (ExtendedFloatUse(head.group(), UNREADABLE_LIST, head.start()) for head, end in groups if end is None)
    for text in (measured, without_groups(measured, groups)):
        yield from (ExtendedFloatUse("long double", LONG_DOUBLE, offset) for offset in _long_double_offsets(text))


def _word_uses(code: str) -> Iterator[ExtendedFloatUse]:
    for found in WORD_RE.finditer(code):
        if found.group() in COMPLEX_TYPE_WORDS:
            yield ExtendedFloatUse(found.group(), COMPLEX, found.start())
        elif found.group() in EXTENDED_FLOAT_BUILTINS:
            yield ExtendedFloatUse(found.group(), EXTENDED_FLOAT_BUILTIN, found.start())


def extended_float_uses(code: str, unreadable: list[LineSpan]) -> list[ExtendedFloatUse]:
    for limit in GCC_DOUBLE_LIMITS:
        code = code.replace(limit, " " * len(limit))
    uses = [
        *_word_uses(code),
        *_long_double_types(code, unreadable),
        *(ExtendedFloatUse(found.group(), LONG_DOUBLE, found.start()) for found in _LONG_DOUBLE_CONSTANT_RE.finditer(code)),
        *(
            ExtendedFloatUse(found.group(), COMPLEX, found.start())
            for found in _NUMBER_RE.finditer(code)
            if _IMAGINARY_UNIT_RE.search(found.group())
        ),
    ]
    return list(dict.fromkeys(uses))


def mentions_an_extended_float(declaration: str) -> bool:
    if any(word in declaration for word in COMPLEX_TYPE_WORDS):
        return True
    return next(_long_double_offsets(declaration), None) is not None
