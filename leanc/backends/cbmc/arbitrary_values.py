from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from leanc.backends.cbmc.output import MESSAGE_TEXT_KEY, MESSAGE_TYPE_KEY
from leanc.backends.counterexample.locations import location_from_cbmc
from leanc.foundation.models import Location

__all__ = ["ARBITRARY_VALUES", "ARBITRARY_VALUE_RULE_ID", "ArbitraryValue", "arbitrary_values", "no_certain_answer"]

ARBITRARY_VALUE_RULE_ID, ARBITRARY_VALUES = "cbmc-arbitrary-value", "arbitrary_values"
WARNING_TYPE = "WARNING"
IGNORED = "warning: ignoring "
MAX_LISTED_VALUES = 3
NOTES_OF_THE_LINKER = (
    "conflicting implicit function declaration \"", "conflicting weak function declaration \"", "conflicting function alias declaration \"",
    "conflicting function declarations \"",
)
_SIZE_OF_ITS_OWN_MEMORY_RE = re.compile(
    r"infinity\n  \* type: unsignedbv(?:\n {6}\* .*)*\n  \* #source_location: ?\n    \* file: <built-in-additions>(?:\n    \* .*)*"
)
_EXPRESSION_RE = re.compile(r"(?P<name>\S+)\n")
_PLACE_RE = re.compile(r"\n(?P<indent> *)\* #source_location: ?\n(?P=indent)  \* file: (?P<file>[^<\n].*)\n(?P=indent)  \* line: (?P<line>\d+)\n(?P=indent)  \* function: \S")
_TYPE_RE = re.compile(r"\n(?P<indent> *)\* type: .*(?:\n(?P=indent) {2,}.*)*")
_RECORD_FROM_A_BYTE_RE = re.compile(r"typecast\n  \* type: (?:struct|union)(?:_tag)?\n")
UNREAD = "an expression that Lean C cannot read from the message"
MADE_UP = "CBMC cannot compute {values} and used an arbitrary value instead, so neither {uncertain} is certain; {remedy}"
VIOLATION_OR_PROBE = "a violation that it reports nor a probe that it reaches"
FLOAT_CONVERSION = "floatbv_typecast"
AS_AN_INTEGER = "convert the number through an int or unsigned variable"
BLOCK_OF_CONSTANT_SIZE = (
    "CBMC cannot read a record of one byte with bit-fields in a heap block whose size is no constant: let the harness give the block a constant size"
)
ANOTHER_WAY = "compute this value in another way"


@dataclass(frozen=True)
class ArbitraryValue:
    expression: str
    location: Location | None = None
    is_a_record_from_a_byte: bool = False

    @classmethod
    def read(cls, ignored: str) -> ArbitraryValue:
        expression, place = _EXPRESSION_RE.match(ignored), _PLACE_RE.search(_TYPE_RE.sub("", ignored))
        location = location_from_cbmc(place.groupdict()) if place else None
        return cls(expression["name"] if expression else UNREAD, location, _RECORD_FROM_A_BYTE_RE.match(ignored) is not None)

    def describe(self) -> str:
        return f"{self.expression} at {self.location.short()}" if self.location else self.expression

    @property
    def remedy(self) -> str:
        if self.is_a_record_from_a_byte:
            return BLOCK_OF_CONSTANT_SIZE
        return AS_AN_INTEGER if self.expression == FLOAT_CONVERSION else ANOTHER_WAY


def arbitrary_values(messages: Iterable[dict]) -> list[ArbitraryValue]:
    texts = (str(message.get(MESSAGE_TEXT_KEY, "")).strip("\n") for message in messages if message.get(MESSAGE_TYPE_KEY) == WARNING_TYPE)
    ignored = (text.removeprefix(IGNORED) for text in texts if text.startswith(IGNORED.rstrip()))
    made_up = (text for text in ignored if not text.startswith(NOTES_OF_THE_LINKER) and _SIZE_OF_ITS_OWN_MEMORY_RE.fullmatch(text) is None)
    values = map(ArbitraryValue.read, dict.fromkeys(made_up))
    return list({(value.describe(), value.remedy): value for value in values}.values())


def no_certain_answer(values: Sequence[ArbitraryValue]) -> str:
    named = list(dict.fromkeys(value.describe() for value in values))
    more = f" and {len(named) - MAX_LISTED_VALUES} more" if len(named) > MAX_LISTED_VALUES else ""
    remedies = "; ".join(dict.fromkeys(value.remedy for value in values))
    return MADE_UP.format(values=", ".join(named[:MAX_LISTED_VALUES]) + more, uncertain=VIOLATION_OR_PROBE, remedy=remedies)
