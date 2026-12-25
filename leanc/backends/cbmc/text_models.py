from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field

from leanc.rules.printf_formats import (
    ALTERNATIVE, CHARACTER, LEFT, NO_LIMIT, NUMBERS, OMITTED, PERCENT, SIGN, SIGNED_NUMBERS, SPACE, STAR, STRING, ZERO, Conversion, Part,
    conversions, format_and_lengths, most_read, parsed_format,
)

__all__ = ["ARGUMENTS_NOT_READ", "CHECKS_ON_AGAIN", "UNKNOWN_FORMAT", "with_formats_read", "with_formats_written"]

ARGUMENTS_NOT_READ = "    (void)*format;\n"
CHECKS_WITHOUT_USE = ("bounds", "pointer", "pointer-primitive", "pointer-overflow", "unsigned-overflow", "signed-overflow", "conversion")
CHECKS_OFF = "#pragma CPROVER check push\n" + "".join(f'#pragma CPROVER check disable "{name}"\n' for name in CHECKS_WITHOUT_USE)
CHECKS_ON_AGAIN = "#pragma CPROVER check pop\n"
ERRNO_HELPER = "static void leanc_library_errno(void);\n"
READER = "static __CPROVER_bool leanc_text_ends(const char *text, __CPROVER_size_t most, __CPROVER_size_t room);\n"
STRING_ENDS = "a string argument is readable up to its terminator or its precision"
TEXT_FITS = "the text and its terminator fit the buffer"
TEXT_APART = "the text does not overwrite a string argument"
UNKNOWN_FORMAT = "leanc_model: the format is one that Lean C read in the program"
SIZE_OF_THE_FORMAT = "__CPROVER_OBJECT_SIZE(format)"
OPENING = "    __builtin_va_list leanc_list;\n    __builtin_va_start(leanc_list, format);\n    "
MOST_WRITTEN_WITHOUT_A_LOOP = 64
DECIMAL, HEXADECIMAL, OCTAL = 10, 16, 8
BASES = {"x": HEXADECIMAL, "X": HEXADECIMAL, "o": OCTAL}
BITS_OF_A_DIGIT = {HEXADECIMAL: 4, OCTAL: 3}
LONG_BITS = 64
NARROWED = {8: "char", 16: "short", 32: "int", LONG_BITS: "long"}
SHORTEST_ADDRESS, LONGEST_ADDRESS = 3, 18
NONE = "0"


def _asserted(condition: str, text: str) -> str:
    return f'__CPROVER_assert({condition}, "{text}");'


def _read(text: str, at: str) -> str:
    return f"*({{ &{text}[{at}]; }})"


def _store(at: str, char: str) -> str:
    return f"{_read('s', at)} = {char};"


@dataclass(frozen=True)
class _Piece:
    length: str
    most: int | None
    char: Callable[[str], str]
    limit: str | None = None

    @classmethod
    def of(cls, text: str) -> _Piece:
        codes = text.encode("utf-8")
        return cls(f"{len(codes)}", len(codes), lambda at: f"(char){codes[int(at)]}")

    def written(self) -> list[str]:
        if self.most is None or (self.most > MOST_WRITTEN_WITHOUT_A_LOOP and self.length != f"{self.most}"):
            goes_on = " && ".join(f"k < {end}" for end in (self.limit, self.length) if end is not None)
            stores = [f"for (__CPROVER_size_t k = 0; {goes_on}; k++) {{ if (at + k < last) {{ {_store('at + k', self.char('k'))} }} }}"]
        else:
            places = [f"{at}" for at in range(self.most)]
            stores = [f"if ({at} < {self.length} && at + {at} < last) {{ {_store(f'at + {at}', self.char(at))} }}" for at in places]
        return [*stores, f"at += {self.length};"]


@dataclass
class _Arguments:
    lengths: dict[int, int]
    lines: list[str] = field(default_factory=list)
    strings: list[tuple[str, str, str]] = field(default_factory=list)
    taken: int = 0

    def next(self, type_name: str) -> str:
        self.taken += 1
        return f"*({type_name} *)leanc_list[{self.taken - 1}]"

    def room(self) -> str:
        length = self.lengths.get(self.taken - 1)
        return NO_LIMIT if length is None else f"{length}ul"

    def number(self, spelled: str | None, name: str) -> str | None:
        if spelled != STAR:
            return spelled or (spelled if spelled is OMITTED else NONE)
        self.lines.append(f"int {name} = {self.next('int')};")
        return name


def _most_digits(bits: int, base: int) -> int:
    return len(f"{2**bits - 1}") if base == DECIMAL else -(-bits // BITS_OF_A_DIGIT[base])


def _word(bits: int) -> str:
    return "long" if bits == LONG_BITS else "int"


def _digits(conversion: Conversion, most: int, name: str) -> list[str]:
    base, word = BASES.get(conversion.kind, DECIMAL), f"unsigned {_word(conversion.bits)}"
    count = " + ".join(["1", *(f"(m{name} >= {base**at}ul)" for at in range(1, most))])
    if base == DECIMAL:
        rests = [f"{word} m{name}_{at} = {f'm{name}_{at - 1} / 10' if at else f'm{name}'};" for at in range(most)]
        digits = [f"(char)('0' + m{name}_{at} % 10)" for at in range(most)]
    else:
        values = [f"(m{name} >> {at * BITS_OF_A_DIGIT[base]} & {base - 1})" for at in range(most)]
        letter, rests = "A" if conversion.kind.isupper() else "a", []
        digits = [f"(char)({value} < 10 ? '0' + {value} : '{letter}' - 10 + {value})" for value in values]
    return [*rests, f"char d{name}[{most}] = {{{', '.join(digits)}}};", f"__CPROVER_size_t n{name} = {count};"]


def _magnitude(taken: _Arguments, conversion: Conversion, name: str) -> tuple[int, str]:
    word, narrowed = _word(conversion.bits), NARROWED[conversion.bits]
    if conversion.kind in SIGNED_NUMBERS:
        plus = "'+'" if SIGN in conversion.flags else "' '" if SPACE in conversion.flags else None
        taken.lines += [
            f"{word} v{name} = (signed {narrowed}){taken.next(word)};",
            f"unsigned {word} m{name} = v{name} < 0 ? 0u - (unsigned {word})v{name} : (unsigned {word})v{name};",
            f"__CPROVER_size_t s{name} = {f'v{name} < 0' if plus is None else 1};",
        ]
        return 1, "'-'" if plus is None else f"(v{name} < 0 ? '-' : {plus})"
    taken.lines.append(f"unsigned {word} m{name} = (unsigned {narrowed}){taken.next(f'unsigned {word}')};")
    prefixed = ALTERNATIVE in conversion.flags and BASES[conversion.kind] == HEXADECIMAL
    taken.lines.append(f"__CPROVER_size_t s{name} = {f'm{name} != 0 ? 2 : 0' if prefixed else 0};")
    return (2, f"({{at}} == 0 ? '0' : '{conversion.kind}')") if prefixed else (0, NONE)


def _number(taken: _Arguments, conversion: Conversion, width: str, precision: str | None, name: str) -> _Piece:
    before, sign = _magnitude(taken, conversion, name)
    most = _most_digits(conversion.bits, BASES.get(conversion.kind, DECIMAL))
    lines = _digits(conversion, most, name)
    if conversion.kind == "o" and ALTERNATIVE in conversion.flags:
        lines.append(f"n{name} += m{name} != 0;")
    elif precision is not OMITTED:
        lines.append(f"n{name} -= m{name} == 0 && {precision} == 0;")
    least = [] if precision is OMITTED else [f"{precision}"]
    if ZERO in conversion.flags and LEFT not in conversion.flags and width != NONE and (precision is OMITTED or conversion.precision == STAR):
        unless = "" if precision is OMITTED else f"{precision} >= 0 ? 0 : "
        least.append(f"({unless}{width} - (int)s{name})")
    lines += [f"n{name} = (long){number} > (long)n{name} ? (__CPROVER_size_t){number} : n{name};" for number in least]
    taken.lines += [*lines, f"__CPROVER_size_t t{name} = s{name} + n{name};"]
    filled = [width] if ZERO in conversion.flags else []
    longest = max([most + (conversion.kind == "o"), *(int(number) for number in (precision, *filled) if number and number.isdigit())])
    is_open = STAR in (conversion.width, conversion.precision)
    may_be_longer = is_open or longest > most

    def char(at: str) -> str:
        place = f"n{name} - 1 - ({at} - s{name})"
        digit = f"({place} < {most} ? d{name}[{place}] : '0')" if may_be_longer else f"d{name}[{place}]"
        return f"({at} < s{name} ? {sign.format(at=at)} : {digit})" if before else digit

    return _Piece(f"t{name}", None if is_open else longest + before, char)


def _text(taken: _Arguments, precision: str | None, name: str) -> _Piece:
    most = most_read(precision)
    argument, room = taken.next("const char *"), taken.room()
    is_there = f"n{name} < {room} && __CPROVER_r_ok(t{name}, n{name} + 1) && {_read(f't{name}', f'n{name}')} == 0"
    taken.lines += [
        f"const char *t{name} = {argument};",
        f"__CPROVER_size_t limit{name} = leanc_text_limit(t{name}, {most}, {room});",
        f"__CPROVER_size_t n{name} = leanc_text_length(t{name}, limit{name});",
        _asserted(f"n{name} == {most} ? t{name} != 0 : {is_there}", STRING_ENDS),
    ]
    taken.strings.append((f"t{name}", f"n{name}", most))
    known = int(precision) if precision and precision.isdigit() else None
    return _Piece(f"n{name}", known, lambda at: _read(f"t{name}", at), f"limit{name}")


def _address(taken: _Arguments, name: str) -> _Piece:
    taken.next("void *")
    any_length = f"n{name} >= {SHORTEST_ADDRESS} && n{name} <= {LONGEST_ADDRESS}"
    any_text = " && ".join(f"leanc_any_text{name}[{at}] != 0" for at in range(LONGEST_ADDRESS))
    taken.lines += [
        f"__CPROVER_size_t n{name}; char leanc_any_text{name}[{LONGEST_ADDRESS}];", f"__CPROVER_assume({any_length} && {any_text});",
    ]
    return _Piece(f"n{name}", LONGEST_ADDRESS, lambda at: f"leanc_any_text{name}[{at}]")


def _padded(taken: _Arguments, conversion: Conversion, width: str, name: str, body: _Piece) -> _Piece:
    if width == NONE:
        return body
    is_known = conversion.width != STAR
    columns = f"{width}ul" if is_known else f"({width} < 0 ? 0ul - (unsigned long){width} : (unsigned long){width})"
    is_left = "1" if LEFT in conversion.flags else NONE if is_known else f"{width} < 0"
    taken.lines += [
        f"__CPROVER_size_t w{name} = {columns} > {body.length} ? {columns} : {body.length};",
        f"__CPROVER_size_t l{name} = {is_left} ? 0 : w{name} - {body.length};",
    ]

    def char(at: str) -> str:
        return f"({at} >= l{name} && {at} - l{name} < {body.length} ? {body.char(f'({at} - l{name})')} : ' ')"

    return _Piece(f"w{name}", max(int(width), body.most) if is_known and body.most is not None else None, char)


def _piece(taken: _Arguments, part: Part, name: str) -> _Piece:
    if isinstance(part, str) or part.kind == PERCENT:
        return _Piece.of(part if isinstance(part, str) else PERCENT)
    width = taken.number(part.width, f"width{name}") or NONE
    precision = taken.number(part.precision, f"precision{name}")
    if part.kind in NUMBERS:
        body = _number(taken, part, width, precision, name)
    elif part.kind == STRING:
        body = _text(taken, precision, name)
    elif part.kind == CHARACTER:
        taken.lines.append(f"char c{name} = (char){taken.next('int')};")
        body = _Piece("1", 1, lambda at: f"c{name}")
    else:
        body = _address(taken, name)
    return _padded(taken, part, width, name, body)


def _apart(string: str, length: str, most: str) -> str:
    begin, written = f"__CPROVER_POINTER_OFFSET({string})", "__CPROVER_POINTER_OFFSET(s)"
    read, is_elsewhere = f"{length} + ({length} < {most})", f"__CPROVER_POINTER_OBJECT({string}) != __CPROVER_POINTER_OBJECT(s)"
    return _asserted(f"{is_elsewhere} || {read} == 0 || {begin} + {read} <= {written} || {written} + last < {begin}", TEXT_APART)


def _writes(literal: str) -> list[str]:
    text, lengths = format_and_lengths(literal)
    taken = _Arguments(lengths)
    pieces = [_piece(taken, part, f"{position}") for position, part in enumerate(parsed_format(text) or ())]
    stores = [line for piece in pieces for line in piece.written()]
    return [
        *taken.lines, f"length = {' + '.join(['0ul', *(piece.length for piece in pieces)])};", "if (n != 0) {",
        "__CPROVER_size_t at = 0, last = length < n ? length : n - 1;", _asserted("__CPROVER_w_ok(s, last + 1)", TEXT_FITS),
        *(_apart(*string) for string in taken.strings), *stores, _store("last", "0"), "}",
    ]


def _reads(literal: str) -> list[str]:
    text, lengths = format_and_lengths(literal)
    taken = _Arguments(lengths)
    for conversion in conversions(parsed_format(text) or ()):
        taken.taken += conversion.width == STAR
        place = taken.taken
        precision = taken.number(conversion.precision, f"precision{place}")
        if conversion.kind == STRING:
            taken.strings.append((taken.next("const char *"), taken.room(), most_read(precision)))
        elif conversion.kind != PERCENT:
            taken.taken += 1
    return [*taken.lines, *(_asserted(f"leanc_text_ends({string}, {most}, {room})", STRING_ENDS) for string, room, most in taken.strings)]


def _cases(bodies: Mapping[str, str], otherwise: str) -> str:
    return "".join(f"if ({condition}) {{\n{body}\n}} else " for condition, body in bodies.items()) + f"{{ {otherwise} }}"


def _told_apart(bodies: Mapping[bytes, str], otherwise: str) -> str:
    def among(is_one_of_them: Callable[[bytes], bool]) -> str:
        return _told_apart({codes: body for codes, body in bodies.items() if is_one_of_them(codes)}, otherwise)

    sizes = sorted({len(codes) for codes in bodies})
    if len(sizes) != 1:
        return _cases({f"{SIZE_OF_THE_FORMAT} == {size}": among(lambda codes: len(codes) == size) for size in sizes}, otherwise)
    columns = [sorted(set(column)) for column in zip(*bodies)]
    differing = next((at for at, column in enumerate(columns) if len(column) > 1), None)
    if differing is not None:
        return _cases({_holds(differing, code): among(lambda codes: codes[differing] == code) for code in columns[differing]}, otherwise)
    [(codes, body)] = bodies.items()
    return _cases({" && ".join([f"{SIZE_OF_THE_FORMAT} == {len(codes)}", *(_holds(at, code) for at, code in enumerate(codes))]): body}, otherwise)


def _holds(at: int, code: int) -> str:
    return f"format[{at}] == (char){code}"


def _branches(formats: Iterable[str], lines: Callable[[str], list[str]], otherwise: str) -> str:
    return f"{OPENING}{_told_apart({text.encode('utf-8') + bytes(1): chr(10).join(lines(text)) for text in formats}, otherwise)}\n"


def with_formats_written(section: str, formats: Iterable[str], *, are_complete: bool) -> str:
    otherwise = _asserted("0", UNKNOWN_FORMAT) if are_complete else "__CPROVER_assume(0);"
    return section.replace(ARGUMENTS_NOT_READ, _branches(formats, _writes, otherwise))


def with_formats_read(section: str, formats: Iterable[str], *, are_complete: bool) -> str:
    branches = _branches(formats, _reads, _asserted("0", UNKNOWN_FORMAT) if are_complete else "")
    reading = f"{ARGUMENTS_NOT_READ}{CHECKS_OFF}{branches}{CHECKS_ON_AGAIN}"
    return section.replace(ERRNO_HELPER, ERRNO_HELPER + READER).replace(ARGUMENTS_NOT_READ, reading)
