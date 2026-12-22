from __future__ import annotations

import re
from enum import Enum
from fractions import Fraction
from typing import NamedTuple

__all__ = ["canonical_number", "double_of_long_double"]

MAX_LITERAL_CHARS = 128
MAX_DECIMAL_EXPONENT = 400
MAX_BINARY_EXPONENT = 2000
HEX_DIGIT_BITS = 4
FLOAT_SUFFIX = "f"
LONG_DOUBLE_SUFFIX = "l"
_INTEGER_RE = re.compile(
    r"(?:0[xX](?P<hex>[0-9a-fA-F]+)|0[bB](?P<binary>[01]+)|(?P<octal>0[0-7]*)|(?P<decimal>[1-9][0-9]*))"
    r"(?P<suffix>[uU]?(?:ll|LL|[lL])?|(?:ll|LL|[lL])[uU])"
)
_BASES = {"hex": 16, "binary": 2, "octal": 8, "decimal": 10}
_DECIMAL_FLOAT_RE = re.compile(r"(?=[0-9.]*[.eE])([0-9]*)\.?([0-9]*)(?:[eE]([+-]?[0-9]+))?([fFlL]?)")
_HEX_FLOAT_RE = re.compile(r"0[xX]([0-9a-fA-F]*)\.?([0-9a-fA-F]*)[pP]([+-]?[0-9]+)([fFlL]?)")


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
    X87 = (64, -16445, 16384)
    BINARY128 = (113, -16494, 16384)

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


def _canonical_integer(literal: re.Match[str]) -> str | None:
    base = next(name for name in _BASES if literal[name] is not None)
    value = int(literal[base], _BASES[base])
    suffix = literal["suffix"].lower()
    asks_unsigned, longs = "u" in suffix, suffix.count("l")
    for candidate in _LP64_INTEGER_TYPES:
        if longs and not candidate.is_long:
            continue
        allowed = candidate.unsigned if asks_unsigned else not (candidate.unsigned and base == "decimal")
        if allowed and value < 1 << candidate.value_bits:
            return f"{value}:{candidate.name}{' long' if longs > 1 else ''}"
    return None


def _float_literal(text: str) -> tuple[Fraction, str] | None:
    if len(text) > MAX_LITERAL_CHARS:
        return None
    decimal = _DECIMAL_FLOAT_RE.fullmatch(text)
    literal = decimal or _HEX_FLOAT_RE.fullmatch(text)
    if literal is None or not literal[1] + literal[2]:
        return None
    exponent = int(literal[3] or "0")
    if abs(exponent) > (MAX_DECIMAL_EXPONENT if decimal else MAX_BINARY_EXPONENT):
        return None
    digits, suffix = literal[1] + literal[2], literal[4].lower()
    if decimal:
        return int(digits) * Fraction(10) ** (exponent - len(literal[2])), suffix
    return int(digits, 16) * _power_of_two(exponent - HEX_DIGIT_BITS * len(literal[2])), suffix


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


def double_of_long_double(text: str) -> str | None:
    floating = _float_literal(text)
    if floating is None or floating[1] != LONG_DOUBLE_SUFFIX:
        return None
    doubles = set()
    for wide in (FloatFormat.X87, FloatFormat.BINARY128):
        value = wide.rounded(floating[0])
        doubles.add(None if value is None else FloatFormat.BINARY64.rounded(value))
    (double, *others) = doubles
    return None if others or double is None else f"{double}:{FloatFormat.BINARY64.name}"
