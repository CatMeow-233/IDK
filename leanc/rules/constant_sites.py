from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from leanc.rules.preprocessor import Origin
from leanc.rules.project_tokens import Token, project_tokens, with_one_assert_spelling

__all__ = [
    "CHECK_NAME",
    "DISCOVERY_MARK",
    "OFFSET_WORD",
    "ConstantSite",
    "SiteScanError",
    "array_bound_check",
    "checked_constant",
    "constant_sites",
    "discovered_constant",
    "rewritten",
    "shown_constant",
    "shown_difference",
]

ProjectFile = Callable[[str], str | None]
Wrapper = Callable[[int], tuple[str, str]]

CHECK_NAME = "leanc_constant"
DISCOVERY_MARK = "leanc-constant"
NO_SIZE = -1
BEFORE_NO_SIZE = NO_SIZE - 1
OFFSET_WORD = "__builtin_offsetof"
SIZE_WORDS = frozenset({"sizeof", "_Alignof", "__alignof__", "__alignof"})
SITE_WORDS = SIZE_WORDS | {OFFSET_WORD}
PREFIX_OPERATORS = frozenset(
    {"&", "*", "+", "-", "~", "!", "&&", "__extension__", "__real__", "__imag__", "__real", "__imag"}
)
STEP_OPERATORS = frozenset({"++", "--"})
MEMBER_OPERATORS = frozenset({".", "->"})
CLOSING_BRACKETS: Mapping[str, frozenset[str]] = {
    "(": frozenset({")"}),
    "[": frozenset({"]", ":>"}),
    "<:": frozenset({"]", ":>"}),
    "{": frozenset({"}", "%>"}),
    "<%": frozenset({"}", "%>"}),
}
CLOSERS = frozenset().union(*CLOSING_BRACKETS.values())
POSTFIX_OPENERS = frozenset({"(", "[", "<:"})
BRACES = frozenset({"{", "<%"})
UNAMBIGUOUS_OPERAND_STARTS = frozenset({"~", "!"})
POINTER_DECLARATOR = "*"
ENUM_WORD = "enum"
MAX_SHOWN_WORDS = 20
MAX_SHOWN_TEXT = 80
SHOWN_SITE_STRIDE = 1 << 44
_WORD_RE = re.compile(r"[^\W\d]|\$")
_OPERAND_RE = re.compile(r"""[\w$"']|\.\d""")
_LITERAL_RE = re.compile(r'(?:u8|[LuU])?"')


class SiteScanError(ValueError):
    pass


@dataclass(frozen=True)
class ConstantSite:
    start: int
    end: int
    word: str
    text: str
    origin: Origin

    def show(self) -> str:
        return f"{self.text} at {self.origin.file}:{self.origin.line}"


def _closing_brackets(words: Sequence[str]) -> dict[int, int]:
    closing: dict[int, int] = {}
    opened: list[int] = []
    for at, word in enumerate(words):
        if word in CLOSING_BRACKETS:
            opened.append(at)
        elif word in CLOSERS and opened and word in CLOSING_BRACKETS[words[opened[-1]]]:
            closing[opened.pop()] = at
        elif word in CLOSERS:
            opened.clear()
    return closing


class _Operands:
    def __init__(self, tokens: Sequence[Token]) -> None:
        self.tokens = tokens
        self.words = [token.text for token in tokens]
        self.closing = _closing_brackets(self.words)

    def word(self, at: int) -> str:
        return self.words[at] if at < len(self.words) else ""

    def unreadable(self, at: int, why: str) -> SiteScanError:
        origin = self.tokens[min(at, len(self.tokens) - 1)].origin
        return SiteScanError(f"{why} at {origin.file}:{origin.line}")

    def after_group(self, at: int) -> int:
        if at not in self.closing:
            raise self.unreadable(at, "no closed group")
        return self.closing[at] + 1

    def site_end(self, at: int) -> int:
        return self.after_group(at + 1) if self.words[at] == OFFSET_WORD else self.operand_end(at + 1)

    def operand_end(self, at: int) -> int:
        castable = False
        while True:
            word = self.word(at)
            if word in SIZE_WORDS or word in STEP_OPERATORS or word in PREFIX_OPERATORS:
                castable = word in PREFIX_OPERATORS
                at += 1
                continue
            if word != "(":
                return self.postfix_end(self.after_primary(at))
            after = self.after_group(at)
            if self.word(after) in BRACES:
                return self.postfix_end(self.after_group(after))
            if not (castable and self.is_cast(after)):
                return self.postfix_end(after)
            at = after

    def is_cast(self, after: int) -> bool:
        follower = self.word(after)
        starts_an_operand = follower in UNAMBIGUOUS_OPERAND_STARTS or _OPERAND_RE.match(follower) is not None
        return starts_an_operand or self.words[after - 2] == POINTER_DECLARATOR

    def after_primary(self, at: int) -> int:
        if _OPERAND_RE.match(self.word(at)) is None:
            raise self.unreadable(at, "an operand that does not start like an expression")
        after = at + 1
        while _LITERAL_RE.match(self.words[at]) and _LITERAL_RE.match(self.word(after)):
            after += 1
        return after

    def postfix_end(self, at: int) -> int:
        while True:
            word = self.word(at)
            if word in POSTFIX_OPENERS:
                at = self.after_group(at)
            elif word in MEMBER_OPERATORS:
                at += 2
            elif word in STEP_OPERATORS:
                at += 1
            else:
                return at

    def defines_enumerators(self, at: int) -> bool:
        after = at + 1
        while self.word(after) == "(" or _WORD_RE.match(self.word(after)):
            after = self.after_group(after) if self.word(after) == "(" else after + 1
        return self.word(after) in BRACES

    def site(self, at: int) -> ConstantSite:
        end = self.site_end(at)
        if end > len(self.tokens):
            raise self.unreadable(at, "an operand that does not end")
        first, last = self.tokens[at], self.tokens[end - 1]
        text = " ".join(self.words[at : min(end, at + MAX_SHOWN_WORDS)])[:MAX_SHOWN_TEXT]
        return ConstantSite(first.start, last.start + len(last.text), first.text, text, first.origin)


def _compared_size_words(tokens: list[Token]) -> list[bool]:
    starts = {token.start for token in with_one_assert_spelling(tokens)}
    operands = _Operands(tokens)
    for at, token in enumerate(tokens):
        if token.text == ENUM_WORD and token.start not in starts and operands.defines_enumerators(at):
            raise operands.unreadable(at, "an assert condition that defines an enumerator (glibc writes the condition twice)")
    return [token.start in starts for token in tokens if token.text in SITE_WORDS]


def constant_sites(text: str, project_file: ProjectFile, *, before_conversion: str | None = None) -> tuple[ConstantSite, ...]:
    if not any(word in text for word in SITE_WORDS):
        return ()
    tokens = project_tokens(text, project_file, code_only=True)
    operands = _Operands(tokens)
    spelled = [at for at, word in enumerate(operands.words) if word in SITE_WORDS]
    if before_conversion is None or before_conversion == text:
        compared = _compared_size_words(tokens)
    else:
        compared = _compared_size_words(project_tokens(before_conversion, project_file, code_only=True))
    if len(compared) != len(spelled):
        raise SiteScanError("the text with converted enum operands holds other size words than the text itself")
    sites = tuple(operands.site(at) for at, kept in zip(spelled, compared) if kept)
    taken = next((at for at, word in enumerate(operands.words) if word.startswith(CHECK_NAME)), None)
    if sites and taken is not None:
        raise operands.unreadable(taken, f"the name {operands.words[taken]}, which the constant check inserts itself,")
    return sites


def rewritten(text: str, sites: Mapping[int, ConstantSite], wrapper: Wrapper) -> str:
    inserted: list[tuple[int, int, int, str]] = []
    for number, site in sites.items():
        before, after = wrapper(number)
        inserted += [(site.start, 1, site.start, before), (site.end, 0, -site.start, after)]
    pieces: list[str] = []
    position = 0
    for offset, _, _, piece in sorted(inserted):
        pieces += [text[position:offset], piece]
        position = offset
    return "".join([*pieces, text[position:]])


def discovered_constant(number: int) -> tuple[str, str]:
    name = f"{CHECK_NAME}_{number}"
    assertion = f'_Static_assert({name} == {NO_SIZE}, "{DISCOVERY_MARK}:{number}");'
    return f"(sizeof(enum {{ {name}_before = {BEFORE_NO_SIZE}, {name} = ", f" }}) * 0 + sizeof(struct {{ {assertion} int m; }}) * 0 + {name})"


def checked_constant(values: Mapping[int, int]) -> Wrapper:
    def wrapper(number: int) -> tuple[str, str]:
        value = values[number]
        return f"(sizeof(enum {{ {CHECK_NAME}_{number} = sizeof(char[", f" == {value} ? 1 : -1]) }}) * 0 + {value})"

    return wrapper


def array_bound_check(values: Mapping[int, int]) -> Wrapper:
    return lambda number: ("(sizeof(char[", f" == {values[number]} ? 1 : -1]) * 0 + {values[number]})")


def shown_constant(values: Mapping[int, int]) -> Wrapper:
    def wrapper(number: int) -> tuple[str, str]:
        name, value = f"{CHECK_NAME}_{number}", values[number]
        size = f"{name} == {value} ? 1 : -{(number + 1) * SHOWN_SITE_STRIDE} - (long long){name}"
        return f"(sizeof(enum {{ {name} = ", f", {name}_shown = sizeof(char[{size}]) }}) * 0 + {value})"

    return wrapper


def shown_difference(negative_size: int) -> tuple[int, int]:
    number, value = divmod(-negative_size, SHOWN_SITE_STRIDE)
    return number - 1, value
