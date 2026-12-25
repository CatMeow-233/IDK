from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from leanc.backends.cbmc.function_references import FunctionReference, function_references, operands, without_casts
from leanc.backends.cbmc.symbol_table import SymbolTable, named_sub, node_id
from leanc.rules.library_models import FORMAT_ARGUMENT, TEXT_WRITERS
from leanc.rules.printf_formats import ReadArgument, conversions, format_and_lengths, parsed_format, read_arguments

__all__ = [
    "BUILD_THE_TEXT", "CAST_THE_ARGUMENT", "LITERAL_FORMAT", "LITERAL_STRINGS", "ONE_FOR_EACH", "PLAIN_CONVERSIONS", "UNREAD_CONVERSION",
    "Formats", "format_problem", "formats_in_use",
]

INTEGER_TYPES, FLOATING_TYPE = frozenset({"signedbv", "unsignedbv"}), "floatbv"
PROMOTED_FLOAT = ("32", "64")
POINTER_TYPE, ANY_TYPE, BYTE_WIDTH = "pointer", "empty", "8"
UNREAD_BYTE = "\ufffd"
LITERAL_FORMAT = 'write the format in the call and pass the text as an argument, as in printf("%s", text)'
UNREAD_CONVERSION = "use only conversions that print an argument, with a length that C defines for them"
ONE_FOR_EACH = "pass one argument for each conversion"
LITERAL_STRINGS = "in the inductive gate pass a literal format whose %s arguments are string literals, and print other strings with fputs()"
BUILD_THE_TEXT = (
    "in the inductive gate CBMC does not pass on the arguments of a function with a variable number of them; copy the characters in a loop"
)
PLAIN_CONVERSIONS = (
    "Lean C models %d, %i, %u, %x, %X, %o, %c, %s and %p with the lengths hh, h, l, ll, j, z and t and the flags C defines for them; write "
    "the text with these"
)
CAST_THE_ARGUMENT = "pass an argument of the type the conversion reads, for example with a cast"


@dataclass(frozen=True)
class Formats:
    texts: tuple[str, ...]
    are_complete: bool


def _literal(node: Any) -> str | None:
    *_, inner = without_casts(node)
    element = operands(inner)[0] if node_id(inner) == "address_of" and operands(inner) else None
    parts = operands(element)
    if node_id(element) != "index" or len(parts) != 2 or node_id(parts[0]) != "string_constant":
        return None
    return node_id(named_sub(parts[0], "value")) if node_id(named_sub(parts[1], "value")) == "0" else None


def _is_literal(node: Any) -> bool:
    *_, inner = without_casts(node)
    if node_id(inner) == "if":
        return all(_is_literal(part) for part in operands(inner)[1:])
    return _literal(inner) is not None


def _format_and_arguments(reference: FunctionReference) -> tuple[str | None, Sequence[Any]]:
    given = (reference.arguments or ())[FORMAT_ARGUMENT[reference.function] :]
    return _literal(given[0]) if given else None, given[1:]


def _fits(argument: Any, reads: ReadArgument) -> bool:
    given = named_sub(argument, "type")
    width = node_id(named_sub(given, "width"))
    if reads.is_floating:
        return node_id(given) == FLOATING_TYPE and (width == f"{reads.bits}" or (width, f"{reads.bits}") == PROMOTED_FLOAT)
    if not reads.is_pointer:
        return node_id(given) in INTEGER_TYPES and width == f"{reads.bits}"
    pointee = operands(given)[0] if node_id(given) == POINTER_TYPE and operands(given) else None
    is_byte = node_id(pointee) in INTEGER_TYPES and node_id(named_sub(pointee, "width")) == BYTE_WIDTH
    return pointee is not None and (not reads.is_string or is_byte or node_id(pointee) == ANY_TYPE)


def _model_reads(function: str, reads: Sequence[ReadArgument], given: Sequence[Any]) -> bool:
    return function in TEXT_WRITERS or any(read.is_string and not _is_literal(argument) for read, argument in zip(reads, given))


def _problem_of_the_arguments(function: str, text: str, given: Sequence[Any], *, arguments_arrive: bool) -> tuple[str, str] | None:
    parts = parsed_format(text)
    if parts is None:
        return f"has a conversion in {text!r} that writes memory or that Lean C does not read", UNREAD_CONVERSION
    reads = [read for conversion in conversions(parts) for read in read_arguments(conversion)]
    if len(reads) > len(given):
        return f"has fewer arguments than {text!r} reads", ONE_FOR_EACH
    model_reads = _model_reads(function, reads, given)
    if not arguments_arrive:
        if function in TEXT_WRITERS:
            return "is called", BUILD_THE_TEXT
        return (f"reads a string for {text!r} that CBMC's model does not read", LITERAL_STRINGS) if model_reads else None
    unmodelled = [conversion.spelled for conversion in conversions(parts) if function in TEXT_WRITERS and not conversion.is_defined]
    if unmodelled:
        return f"writes {unmodelled[0]} in {text!r}", PLAIN_CONVERSIONS
    if model_reads and UNREAD_BYTE in text:
        return f"has a character in {text!r} that Lean C cannot read", LITERAL_FORMAT
    for at, read in enumerate(reads):
        if not _fits(given[at], read):
            return f"gives {read.conversion.spelled} in {text!r} an argument of another type (argument {at + 1} after the format)", CAST_THE_ARGUMENT
    return None


def format_problem(reference: FunctionReference, *, arguments_arrive: bool) -> str | None:
    literal, given = _format_and_arguments(reference)
    if literal is None:
        return f"is used without a literal format; {LITERAL_FORMAT}"
    text, _ = format_and_lengths(literal)
    problem = _problem_of_the_arguments(reference.function, text, given, arguments_arrive=arguments_arrive)
    return "; ".join(problem) if problem else None


def _reads_more_than_literals(reference: FunctionReference) -> bool:
    literal, given = _format_and_arguments(reference)
    reads = [read for conversion in conversions(parsed_format(format_and_lengths(literal or "")[0]) or ()) for read in read_arguments(conversion)]
    return len(reads) <= len(given) and _model_reads(reference.function, reads, given)


def formats_in_use(tables: Iterable[SymbolTable], called: Collection[str]) -> dict[str, Formats]:
    printers = FORMAT_ARGUMENT.keys() & called
    if not printers:
        return {}
    calls = [
        reference
        for table in tables
        for symbol in table.values()
        if not symbol.is_type and not printers.isdisjoint(symbol.value_symbols)
        for reference in function_references(symbol.value_node, {name for name in printers if name in table and not table[name].has_value})
    ]
    found: dict[str, Formats] = {}
    for function in printers:
        of_function = [call for call in calls if call.function == function]
        read = [call for call in of_function if format_problem(call, arguments_arrive=True) is None]
        if function in TEXT_WRITERS or any(map(_reads_more_than_literals, read)):
            texts = [text for call in read if (text := _format_and_arguments(call)[0]) is not None and UNREAD_BYTE not in text]
            found[function] = Formats(tuple(sorted(set(texts))), are_complete=0 < len(texts) == len(of_function))
    return found
