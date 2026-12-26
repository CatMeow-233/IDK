from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import NamedTuple

__all__ = [
    "ALTERNATIVE", "CHARACTER", "LEFT", "NO_LIMIT", "NUMBERS", "OMITTED", "PERCENT", "POINTER", "SIGN", "SIGNED_NUMBERS", "SPACE", "STAR", "STRING",
    "ZERO", "Conversion", "Part", "ReadArgument", "conversions", "format_and_lengths", "lengths_behind_the_format", "most_read", "parsed_format",
    "read_arguments",
]

LEFT, SIGN, SPACE, ALTERNATIVE, ZERO = "-", "+", " ", "#", "0"
NUMBERS, CHARACTER, STRING, POINTER, PERCENT = "diouxX", "c", "s", "p", "%"
SIGNED_NUMBERS, ALTERNATIVE_NUMBERS, FLOATING_NUMBERS = "di", "oxX", "aAeEfFgG"
STAR, OMITTED = "*", None
INT_BITS, LONG_BITS, LONG_DOUBLE_BITS = 32, 64, 128
LENGTH_OF_A_LONG_DOUBLE = "L"
BITS_OF_LENGTH = {"hh": 8, "h": 16, "": INT_BITS, **dict.fromkeys(("l", "ll", "j", "z", "t"), LONG_BITS)}
END_OF_THE_FORMAT, LENGTHS_MARK = "\0", "lean_c_lengths:"
INT_MAX = 2 ** (INT_BITS - 1) - 1
NO_LIMIT = "~0ul"
CONVERSION_RE = re.compile(
    r"%(?P<flags>[-+ #0']*)(?P<width>\*|[0-9]{1,10})?(?:\.(?P<precision>\*|[0-9]{0,10}))?"
    rf"(?P<length>(?:hh?|ll?|j|z|t)(?=[{NUMBERS}])|l(?=[{FLOATING_NUMBERS}{CHARACTER}])|{LENGTH_OF_A_LONG_DOUBLE}(?=[{FLOATING_NUMBERS}]))?"
    rf"(?P<kind>[{NUMBERS}{FLOATING_NUMBERS}{CHARACTER}{POINTER}{STRING}{PERCENT}])"
)
LENGTH_OF_AN_ARGUMENT = "[0-9]{1,19}=[0-9]{1,19}"
LENGTHS_RE = re.compile(rf"{END_OF_THE_FORMAT}{LENGTHS_MARK}({LENGTH_OF_AN_ARGUMENT}(?:,{LENGTH_OF_AN_ARGUMENT})*)\Z")
FLAGS_WITH_A_MEANING = {
    **dict.fromkeys(SIGNED_NUMBERS, {LEFT, SIGN, SPACE, ZERO}), "u": {LEFT, ZERO},
    **dict.fromkeys(ALTERNATIVE_NUMBERS, {LEFT, ALTERNATIVE, ZERO}), **dict.fromkeys((CHARACTER, STRING, POINTER), {LEFT}),
}


@dataclass(frozen=True)
class Conversion:
    spelled: str
    kind: str
    flags: str
    width: str
    precision: str | None
    length: str

    @property
    def bits(self) -> int:
        return BITS_OF_LENGTH[self.length]

    @property
    def is_defined(self) -> bool:
        if self.kind == PERCENT:
            return self.spelled == PERCENT * 2
        if self.length and self.kind not in NUMBERS:
            return False
        numbers = [int(number) for number in (self.width, self.precision) if number and number != STAR]
        takes_a_precision = self.kind in NUMBERS or self.kind == STRING
        return (
            FLAGS_WITH_A_MEANING.get(self.kind, set()).issuperset(self.flags) and max(numbers, default=0) <= INT_MAX
            and (takes_a_precision or self.precision is OMITTED)
        )


Part = str | Conversion


class ReadArgument(NamedTuple):
    conversion: Conversion
    is_star: bool

    @property
    def bits(self) -> int:
        if self.is_floating:
            return LONG_DOUBLE_BITS if self.conversion.length == LENGTH_OF_A_LONG_DOUBLE else LONG_BITS
        return max(INT_BITS, self.conversion.bits) if not self.is_star and self.conversion.kind in NUMBERS else INT_BITS

    @property
    def is_floating(self) -> bool:
        return not self.is_star and self.conversion.kind in FLOATING_NUMBERS

    @property
    def is_pointer(self) -> bool:
        return not self.is_star and self.conversion.kind in (STRING, POINTER)

    @property
    def is_string(self) -> bool:
        return not self.is_star and self.conversion.kind == STRING


def most_read(precision: str | None) -> str:
    if precision is OMITTED:
        return NO_LIMIT
    precision = precision or "0"
    return f"{precision}ul" if precision.isdigit() else f"({precision} < 0 ? {NO_LIMIT} : (unsigned long){precision})"


def _conversion(match: re.Match[str]) -> Conversion:
    precision = match["precision"]
    written = f"{int(precision)}" if precision and precision != STAR else precision
    return Conversion(match.group(), match["kind"], match["flags"], match["width"] or "", written, match["length"] or "")


def lengths_behind_the_format(lengths: Mapping[int, int]) -> str:
    return f"{LENGTHS_MARK}{','.join(f'{argument}={length}' for argument, length in lengths.items())}"


def format_and_lengths(literal: str) -> tuple[str, dict[int, int]]:
    listed = LENGTHS_RE.search(literal)
    pairs = [pair.split("=") for pair in listed[1].split(",")] if listed else []
    return literal.partition(END_OF_THE_FORMAT)[0], {int(argument): int(length) for argument, length in pairs}


def parsed_format(text: str) -> tuple[Part, ...] | None:
    parts: list[Part] = []
    position = 0
    for match in CONVERSION_RE.finditer(text):
        parts += [text[position : match.start()], _conversion(match)]
        position = match.end()
    parts.append(text[position:])
    if any(isinstance(part, str) and PERCENT in part for part in parts):
        return None
    return tuple(part for part in parts if part)


def conversions(parts: tuple[Part, ...]) -> Iterator[Conversion]:
    return (part for part in parts if isinstance(part, Conversion))


def read_arguments(conversion: Conversion) -> list[ReadArgument]:
    stars = [ReadArgument(conversion, is_star=True) for number in (conversion.width, conversion.precision) if number == STAR]
    return stars if conversion.kind == PERCENT else [*stars, ReadArgument(conversion, is_star=False)]
