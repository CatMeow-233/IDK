from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

__all__ = ["ANNOTATION_PASS_CONSEQUENCE", "ANNOTATION_PASS_SUFFIX", "annotation_pass_problem", "code_lines", "kept_annotation_pass"]

ANNOTATION_PASS_SUFFIX = ".pp"
ANNOTATION_PASS_CONSEQUENCE = (
    "so the C code WP proves would not be the code clang compiles (Frama-C's annotation pass re-lexes its "
    "preprocessed text and dropped or changed code there); no verdict"
)
ANNOTATION_MARK = "\x00"
ANNOTATION_CHAR = "@"
DOXYGEN_GROUP_CHARS = "{}"
MAX_QUOTED_CHARS = 80
_MACRO_LINE_RE = re.compile(r"#(?:define|undef)[ \t]")
_NEWLINE = "\n"
_QUOTES = "\"'"
_BLOCK_OPEN = "/*"
_BLOCK_CLOSE = "*/"
_LINE_OPEN = "//"
_BACKSLASH = "\\"


@dataclass
class _Skeleton:
    text: str
    macro_lines: bool
    position: int = 0
    out: list[str] = field(default_factory=list)

    def at(self, literal: str) -> bool:
        return self.text.startswith(literal, self.position)

    def char(self) -> str:
        return self.text[self.position]

    def done(self) -> bool:
        return self.position >= len(self.text)

    def copy(self, count: int = 1) -> None:
        self.out.append(self.text[self.position : self.position + count])
        self.position += count

    def skip(self, count: int = 1) -> None:
        for char in self.text[self.position : self.position + count]:
            if char == _NEWLINE:
                self.out.append(_NEWLINE)
        self.position += count

    def at_line_start(self) -> bool:
        return self.position == 0 or self.text[self.position - 1] == _NEWLINE


def _escaped_pair(skeleton: _Skeleton, quote: str) -> bool:
    return skeleton.at(_BACKSLASH + quote) or skeleton.at(_BACKSLASH + _BACKSLASH)


def _literal(skeleton: _Skeleton, *, keep: bool) -> None:
    quote = skeleton.char()
    move = skeleton.copy if keep else skeleton.skip
    move()
    while not skeleton.done():
        if _escaped_pair(skeleton, quote):
            move(2)
        elif skeleton.char() == quote:
            move()
            return
        else:
            move()


def _comment(skeleton: _Skeleton) -> None:
    close = skeleton.text.find(_BLOCK_CLOSE, skeleton.position + len(_BLOCK_OPEN) + 1)
    end = len(skeleton.text) if close < 0 else close + len(_BLOCK_CLOSE)
    skeleton.copy(end - skeleton.position)


def _line_comment(skeleton: _Skeleton) -> None:
    newline = skeleton.text.find(_NEWLINE, skeleton.position)
    end = len(skeleton.text) if newline < 0 else newline
    skeleton.copy(end - skeleton.position)


def _annotation_comment(skeleton: _Skeleton) -> bool:
    while not skeleton.done():
        if skeleton.char() == _NEWLINE:
            skeleton.skip()
            return False
        if skeleton.at(_BLOCK_CLOSE):
            skeleton.skip(len(_BLOCK_CLOSE))
            return True
        skeleton.skip()
    return True


def _block_annotation(skeleton: _Skeleton) -> None:
    skeleton.out.append(ANNOTATION_MARK)
    skeleton.skip(len(_BLOCK_OPEN) + 1)
    while not skeleton.done():
        if skeleton.at(_BLOCK_CLOSE):
            skeleton.skip(len(_BLOCK_CLOSE))
            return
        if skeleton.at(_LINE_OPEN):
            skeleton.skip(len(_LINE_OPEN))
            if _annotation_comment(skeleton):
                return
        elif skeleton.char() in _QUOTES:
            _literal(skeleton, keep=False)
        else:
            skeleton.skip()


def _line_annotation(skeleton: _Skeleton) -> None:
    skeleton.out.append(ANNOTATION_MARK)
    skeleton.skip(len(_LINE_OPEN) + 1)
    while not skeleton.done() and skeleton.char() != _NEWLINE:
        if skeleton.at(_LINE_OPEN):
            newline = skeleton.text.find(_NEWLINE, skeleton.position)
            skeleton.skip((len(skeleton.text) if newline < 0 else newline) - skeleton.position)
        elif skeleton.char() in _QUOTES:
            _literal(skeleton, keep=False)
        else:
            skeleton.skip()


def _opens_annotation(skeleton: _Skeleton, opener: str) -> bool:
    start = skeleton.position + len(opener)
    return (
        skeleton.text.startswith(ANNOTATION_CHAR, start)
        and not skeleton.text[start + 1 : start + 2] in tuple(DOXYGEN_GROUP_CHARS)
    )


def _step(skeleton: _Skeleton) -> None:
    if skeleton.macro_lines and skeleton.at_line_start() and _MACRO_LINE_RE.match(skeleton.text, skeleton.position):
        newline = skeleton.text.find(_NEWLINE, skeleton.position)
        skeleton.position = len(skeleton.text) if newline < 0 else newline
    elif skeleton.char() in _QUOTES:
        _literal(skeleton, keep=True)
    elif skeleton.at(_BLOCK_OPEN):
        if _opens_annotation(skeleton, _BLOCK_OPEN):
            _block_annotation(skeleton)
        else:
            _comment(skeleton)
    elif skeleton.at(_LINE_OPEN):
        if _opens_annotation(skeleton, _LINE_OPEN):
            _line_annotation(skeleton)
        else:
            _line_comment(skeleton)
    else:
        skeleton.copy()


def _normalised(line: str) -> str:
    return ANNOTATION_MARK.join(part.strip() for part in line.split(ANNOTATION_MARK))


def code_lines(text: str, *, macro_lines: bool) -> list[str]:
    skeleton = _Skeleton(text, macro_lines)
    while not skeleton.done():
        _step(skeleton)
    return [_normalised(line) for line in "".join(skeleton.out).split(_NEWLINE)]


def _quoted(line: str) -> str:
    shown = line.replace(ANNOTATION_MARK, "/*@ ... */")
    return repr(shown if len(shown) <= MAX_QUOTED_CHARS else shown[:MAX_QUOTED_CHARS] + "...")


def annotation_pass_problem(source: str, preprocessed: str, annotation_pass: str | None) -> str | None:
    if annotation_pass is None:
        return f"Frama-C kept no annotation-pass text of {source} to compare, {ANNOTATION_PASS_CONSEQUENCE}"
    expected = code_lines(preprocessed, macro_lines=True)
    parsed = code_lines(annotation_pass, macro_lines=False)
    for index, (before, after) in enumerate(zip(expected, parsed)):
        if before != after:
            return (
                f"Frama-C's annotation pass over {source} changed line {index + 1} of its preprocessed text "
                f"(preprocessed: {_quoted(before)}; parsed: {_quoted(after)}), {ANNOTATION_PASS_CONSEQUENCE}"
            )
    if len(expected) != len(parsed):
        return (
            f"Frama-C's annotation pass over {source} kept {len(parsed)} of {len(expected)} lines, "
            f"{ANNOTATION_PASS_CONSEQUENCE}"
        )
    return None


def kept_annotation_pass(kept_text_path: Path) -> str | None:
    found = sorted(kept_text_path.parent.glob(f"{kept_text_path.name}*{ANNOTATION_PASS_SUFFIX}"))
    return found[0].read_text(encoding="utf-8", errors="replace") if len(found) == 1 else None
