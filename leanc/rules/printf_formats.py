from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import NamedTuple

__all__ = [
    "ALTERNATIVE", "CHARACTER", "LEFT", "NUMBERS", "OMITTED", "PERCENT", "POINTER", "SIGN", "SIGNED_NUMBERS", "SPACE", "STAR", "STRING",
    "ZERO", "Conversion", "ReadArgument", "Part", "conversions", "format_and_lengths", "lengths_behind_the_format", "parsed_format",
    "read_arguments",
]

LEFT, SIGN, SPACE, ALTERNATIVE, ZERO = "-", "+", " ", "#", "0"
NUMBERS, CHARACTER, STRING, POINTER, PERCENT = "diouxX", "c", "s", "p", "%"
SIGNED_NUMBERS, ALTERNATIVE_NUMBERS = "di", "oxX"
STAR, OMITTED = "*", None
INT_BITS, LONG_BITS = 32, 64
BITS_OF_LENGTH = {"hh": 8, "h": 16, "": INT_BITS, **dict.fromkeys(("l", "ll", "j", "z", "t"), LONG_BITS)}
END_OF_THE_FORMAT, LENGTHS_MARK = "\0", "lean_c_lengths:"
INT_MAX = 2 ** (INT_BITS - 1) - 1
CONVERSION_RE = re.compile(
    r"%(?P<flags>[-+ #0']*)(?P<width>\*|\d+)?(?:\.(?P<precision>\*|\d*))?"
    rf"(?:(?P<length>hh|h|ll|l|j|z|t|L)?(?P<value>[{NUMBERS}aAeEfFgG{CHARACTER}{POINTER}])|(?P<text>[{STRING}{PERCENT}]))"
)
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
    def precision_is_an_argument(self) -> bool:
        return self.precision == STAR

    @property
    def is_defined(self) -> bool:
        if self.kind == PERCENT:
            return self.spelled == PERCENT * 2
        if self.length not in (BITS_OF_LENGTH if self.kind in NUMBERS else ("",)):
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
        return LONG_BITS if self.is_pointer else max(INT_BITS, INT_BITS if self.is_star else self.conversion.bits)

    @property
    def is_pointer(self) -> bool:
        return not self.is_star and self.conversion.kind in (STRING, POINTER)

    @property
    def is_string(self) -> bool:
        return not self.is_star and self.conversion.kind == STRING


def _conversion(match: re.Match[str]) -> Conversion:
    kind, length = match["value"] or match["text"], match["length"] or ""
    return Conversion(match.group(), kind, match["flags"], match["width"] or "", match["precision"], length)


def lengths_behind_the_format(lengths: Mapping[int, int]) -> str:
    return f"{LENGTHS_MARK}{','.join(f'{argument}={length}' for argument, length in lengths.items())}"


def format_and_lengths(literal: str) -> tuple[str, dict[int, int]]:
    _, mark, listed = literal.rpartition(f"{END_OF_THE_FORMAT}{LENGTHS_MARK}")
    pairs = [pair.split("=") for pair in listed.split(",")] if mark else []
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
