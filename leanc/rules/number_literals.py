from __future__ import annotations

import re
from enum import Enum
from fractions import Fraction
from typing import NamedTuple

__all__ = ["canonical_number", "is_an_integer_beyond_double", "is_rounded_twice_by_frama_c", "literals_rounded_twice"]

MAX_LITERAL_CHARS = 128
MAX_DECIMAL_EXPONENT = 400
MAX_BINARY_EXPONENT = 2000
BITS_OF_A_HEXADECIMAL_DIGIT = 4
EXACT_BITS_OF_A_DOUBLE = 53
FLOAT_SUFFIX = "f"
LONG_DOUBLE_SUFFIX = "l"
_INTEGER_RE = re.compile(
    r"(?:0[xX](?P<hex>[0-9a-fA-F]+)|(?P<octal>0[0-7]*)|(?P<decimal>[1-9][0-9]*))"
    r"(?P<suffix>[uU]?(?:ll|LL|[lL])?|(?:ll|LL|[lL])[uU])"
)
_BASES = {"hex": 16, "octal": 8, "decimal": 10}
_HEXADECIMAL_FLOAT_RE = re.compile(r"0[xX](?=[0-9a-fA-F.]*[0-9a-fA-F])([0-9a-fA-F]*)\.?([0-9a-fA-F]*)[pP]([+-]?[0-9]+)[fF]")
_DECIMAL_FLOAT_RE = re.compile(r"(?=[0-9.]*[.eE])([0-9]*)\.?([0-9]*)(?:[eE]([+-]?[0-9]+))?([fFlL]?)")


class _IntegerType(NamedTuple):
    name: str
    value_bits: int
    unsigned: bool
    is_long: bool


_LP64_INTEGER_TYPES = (
    _IntegerType("int", 31, False, False),
    _IntegerType("unsigned", 32, True, False),
    _IntegerType("long", 63, False, True),
    _IntegerType("unsigned long", 64, True, True),
)


class FloatFormat(Enum):
    BINARY32 = (24, -149, 128)
    BINARY64 = (53, -1074, 1024)

    def rounded(self, value: Fraction) -> Fraction | None:
        if value == 0:
            return value
        precision, least_exponent, overflow_exponent = self.value
        exponent = value.numerator.bit_length() - value.denominator.bit_length()
        if value < _power_of_two(exponent):
            exponent -= 1
        unit = _power_of_two(max(exponent - precision + 1, least_exponent))
        rounded = round(value / unit) * unit
        return rounded if 0 < rounded < _power_of_two(overflow_exponent) else None


def _power_of_two(exponent: int) -> Fraction:
    return Fraction(2) ** exponent


def _value(literal: re.Match[str]) -> int:
    base = next(name for name in _BASES if literal[name] is not None)
    return int(literal[base], _BASES[base])


def is_an_integer_beyond_double(text: str) -> bool:
    literal = _INTEGER_RE.fullmatch(text)
    return literal is not None and (len(text) > MAX_LITERAL_CHARS or _value(literal) > 1 << EXACT_BITS_OF_A_DOUBLE)


def _canonical_integer(literal: re.Match[str]) -> str | None:
    value = _value(literal)
    suffix = literal["suffix"].lower()
    asks_unsigned, longs = "u" in suffix, suffix.count("l")
    for candidate in _LP64_INTEGER_TYPES:
        if longs and not candidate.is_long:
            continue
        allowed = candidate.unsigned if asks_unsigned else not (candidate.unsigned and literal["decimal"])
        if allowed and value < 1 << candidate.value_bits:
            return f"{value}:{candidate.name}{' long' if longs > 1 else ''}"
    return None


def _float_literal(text: str) -> tuple[Fraction, str] | None:
    literal = _DECIMAL_FLOAT_RE.fullmatch(text) if len(text) <= MAX_LITERAL_CHARS else None
    if literal is None or not literal[1] + literal[2]:
        return None
    exponent = int(literal[3] or "0")
    if abs(exponent) > MAX_DECIMAL_EXPONENT:
        return None
    return int(literal[1] + literal[2]) * Fraction(10) ** (exponent - len(literal[2])), literal[4].lower()


def canonical_number(text: str) -> str:
    integer = _INTEGER_RE.fullmatch(text) if len(text) <= MAX_LITERAL_CHARS else None
    if integer is not None:
        return _canonical_integer(integer) or text
    floating = _float_literal(text)
    if floating is None or floating[1] == LONG_DOUBLE_SUFFIX:
        return text
    kind = FloatFormat.BINARY32 if floating[1] == FLOAT_SUFFIX else FloatFormat.BINARY64
    rounded = kind.rounded(floating[0])
    return text if rounded is None else f"{rounded}:{kind.name}"


def is_rounded_twice_by_frama_c(text: str) -> bool:
    literal = _HEXADECIMAL_FLOAT_RE.fullmatch(text)
    if literal is None:
        return False
    if len(text) > MAX_LITERAL_CHARS or abs(int(literal[3])) > MAX_BINARY_EXPONENT:
        return True
    value = int(literal[1] + literal[2], 16) * _power_of_two(int(literal[3]) - BITS_OF_A_HEXADECIMAL_DIGIT * len(literal[2]))
    as_double = FloatFormat.BINARY64.rounded(value)
    return as_double is None or FloatFormat.BINARY32.rounded(as_double) != FloatFormat.BINARY32.rounded(value)


def literals_rounded_twice(text: str) -> list[tuple[int, str]]:
    found = [(literal.start(), literal.group()) for literal in _HEXADECIMAL_FLOAT_RE.finditer(text)]
    return [(offset, literal) for offset, literal in found if is_rounded_twice_by_frama_c(literal)]
