from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

__all__ = [
    "ANNOTATION_PASS_CONSEQUENCE",
    "ANNOTATION_PASS_SUFFIX",
    "CodeLines",
    "annotation_pass_problem",
    "annotation_spans",
    "code_lines",
    "kept_annotation_pass",
]

ANNOTATION_PASS_SUFFIX = ".pp"
ANNOTATION_PASS_CONSEQUENCE = (
    "so the C code WP proves would not be the code clang compiles (Frama-C's annotation pass re-lexes its "
    "preprocessed text and dropped or changed code there); no verdict"
)
ANNOTATION_MARK = "\x00"
ANNOTATION_CHAR = "@"
COMMENT_SUFFIXES = ("@{", "@}", "@*")
COMMENT_FRAMA_C_LEAVES_OPEN = "/*@*/"
GHOST_KEYWORD = "ghost"
MAX_QUOTED_CHARS = 80
_MACRO_LINE_RE = re.compile(r"#(?:define|undef)[ \t]")
_GHOST_START_RE = re.compile(r"[ \t\r\n@]*ghost\b")
_PLAIN_RUN_RE = re.compile(r"[^\"'/\n#]*")
_NEWLINE = "\n"
_QUOTES = "\"'"
_BLOCK_OPEN = "/*"
_BLOCK_CLOSE = "*/"
_LINE_OPEN = "//"
_BACKSLASH = "\\"


@dataclass(frozen=True)
class CodeLines:
    lines: list[str]
    broken_literal_line: int | None
    open_comment_line: int | None


@dataclass
class _Reader:
    text: str
    macro_lines: bool
    position: int = 0
    out: list[str] = field(default_factory=list)
    broken_literal_line: int | None = None
    open_comment_line: int | None = None
    annotations: list[slice] = field(default_factory=list)

    def at(self, literal: str) -> bool:
        return self.text.startswith(literal, self.position)

    def char(self) -> str:
        return self.text[self.position]

    def done(self) -> bool:
        return self.position >= len(self.text)

    def line_number(self) -> int:
        return self.text.count(_NEWLINE, 0, self.position) + 1

    def move(self, count: int, *, keep: bool) -> None:
        piece = self.text[self.position : self.position + count]
        self.out.append(piece if keep else _NEWLINE * piece.count(_NEWLINE))
        self.position += len(piece)

    def move_to(self, end: int, *, keep: bool) -> None:
        self.move(max(end, self.position) - self.position, keep=keep)

    def at_line_start(self) -> bool:
        return self.position == 0 or self.text[self.position - 1] == _NEWLINE


def _find(reader: _Reader, literal: str, *, include: bool, after: int = 0) -> int:
    found = reader.text.find(literal, reader.position + after)
    if found < 0:
        return len(reader.text)
    return found + len(literal) if include else found


def _literal(reader: _Reader, *, keep: bool) -> None:
    quote = reader.char()
    start_line = reader.line_number()
    reader.move(1, keep=keep)
    while not reader.done():
        char = reader.char()
        if char == _BACKSLASH and reader.position + 1 < len(reader.text) and reader.text[reader.position + 1] != _NEWLINE:
            reader.move(2, keep=keep)
        elif char == quote:
            reader.move(1, keep=keep)
            return
        elif char == _NEWLINE:
            if reader.broken_literal_line is None:
                reader.broken_literal_line = start_line
            return
        else:
            reader.move(1, keep=keep)


def _c_code_until(reader: _Reader, end: str) -> None:
    while not reader.done() and not reader.at(end):
        if reader.at(_BLOCK_OPEN):
            reader.move_to(_find(reader, _BLOCK_CLOSE, include=True, after=len(_BLOCK_OPEN)), keep=False)
        elif reader.at(_LINE_OPEN):
            reader.move_to(_find(reader, _NEWLINE, include=False), keep=False)
        elif reader.char() in _QUOTES:
            _literal(reader, keep=False)
        else:
            reader.move(1, keep=False)
    if end != _NEWLINE:
        reader.move(len(end), keep=False)


def _is_ghost(reader: _Reader) -> bool:
    return _GHOST_START_RE.match(reader.text, reader.position) is not None


def _annotation(reader: _Reader, opener: str) -> None:
    start = reader.position
    reader.out.append(ANNOTATION_MARK)
    reader.move(len(opener) + 1, keep=False)
    end = _BLOCK_CLOSE if opener == _BLOCK_OPEN else _NEWLINE
    if _is_ghost(reader):
        _c_code_until(reader, end)
    else:
        reader.move_to(_find(reader, end, include=end != _NEWLINE), keep=False)
    reader.annotations.append(slice(start, reader.position))


def _opens_annotation(reader: _Reader, opener: str) -> bool:
    after = reader.position + len(opener)
    if any(reader.text.startswith(suffix, after) for suffix in COMMENT_SUFFIXES):
        return False
    return reader.text.startswith(ANNOTATION_CHAR, after)


def _step(reader: _Reader) -> None:
    if reader.macro_lines and reader.at_line_start() and _MACRO_LINE_RE.match(reader.text, reader.position):
        reader.position = _find(reader, _NEWLINE, include=False)
    elif reader.char() in _QUOTES:
        _literal(reader, keep=True)
    elif reader.at(_BLOCK_OPEN) or reader.at(_LINE_OPEN):
        opener = _BLOCK_OPEN if reader.at(_BLOCK_OPEN) else _LINE_OPEN
        if _opens_annotation(reader, opener):
            _annotation(reader, opener)
        elif opener == _BLOCK_OPEN:
            if reader.open_comment_line is None and reader.at(COMMENT_FRAMA_C_LEAVES_OPEN):
                reader.open_comment_line = reader.line_number()
            reader.move_to(_find(reader, _BLOCK_CLOSE, include=True, after=len(_BLOCK_OPEN)), keep=True)
        else:
            reader.move_to(_find(reader, _NEWLINE, include=False), keep=True)
    else:
        reader.move_to(_PLAIN_RUN_RE.match(reader.text, reader.position + 1).end(), keep=True)


def _normalised(line: str) -> str:
    return ANNOTATION_MARK.join(part.strip() for part in line.split(ANNOTATION_MARK))


def _read(text: str, *, macro_lines: bool) -> _Reader:
    reader = _Reader(text, macro_lines)
    while not reader.done():
        _step(reader)
    return reader


def annotation_spans(text: str, *, macro_lines: bool) -> list[slice]:
    return _read(text, macro_lines=macro_lines).annotations


def code_lines(text: str, *, macro_lines: bool) -> CodeLines:
    reader = _read(text, macro_lines=macro_lines)
    lines = [_normalised(line) for line in "".join(reader.out).split(_NEWLINE)]
    return CodeLines(lines, reader.broken_literal_line, reader.open_comment_line)


def _quoted(line: str) -> str:
    shown = line.replace(ANNOTATION_MARK, "/*@ ... */")
    return repr(shown if len(shown) <= MAX_QUOTED_CHARS else shown[:MAX_QUOTED_CHARS] + "...")


def _broken_literal_problem(source: str, which: str, code: CodeLines) -> str | None:
    if code.broken_literal_line is None:
        return None
    return (
        f"line {code.broken_literal_line} of Frama-C's {which} text of {source} has a string or character literal "
        f"that does not end on its line, {ANNOTATION_PASS_CONSEQUENCE}"
    )


def _open_comment_problem(source: str, parsed: CodeLines) -> str | None:
    if parsed.open_comment_line is None:
        return None
    return (
        f"line {parsed.open_comment_line} of the text Frama-C parses of {source} holds {COMMENT_FRAMA_C_LEAVES_OPEN} (it writes an empty "
        "annotation that way too): Frama-C takes it for the start of a comment and skips the code up to the next */; delete it, "
        f"{ANNOTATION_PASS_CONSEQUENCE}"
    )


def annotation_pass_problem(source: str, preprocessed: str, annotation_pass: str | None) -> str | None:
    if annotation_pass is None:
        return f"Frama-C kept no annotation-pass text of {source} to compare, {ANNOTATION_PASS_CONSEQUENCE}"
    expected = code_lines(preprocessed, macro_lines=True)
    parsed = code_lines(annotation_pass, macro_lines=False)
    broken = _broken_literal_problem(source, "preprocessed", expected) or _broken_literal_problem(source, "parsed", parsed)
    broken = broken or _open_comment_problem(source, parsed)
    if broken is not None:
        return broken
    for index, (before, after) in enumerate(zip(expected.lines, parsed.lines)):
        if before != after:
            return (
                f"Frama-C's annotation pass over {source} changed line {index + 1} of its preprocessed text "
                f"(preprocessed: {_quoted(before)}; parsed: {_quoted(after)}), {ANNOTATION_PASS_CONSEQUENCE}"
            )
    if len(expected.lines) != len(parsed.lines):
        return (
            f"Frama-C's annotation pass over {source} kept {len(parsed.lines)} of {len(expected.lines)} lines, "
            f"{ANNOTATION_PASS_CONSEQUENCE}"
        )
    return None


def kept_annotation_pass(kept_text_path: Path) -> str | None:
    found = sorted(kept_text_path.parent.glob(f"{kept_text_path.name}*{ANNOTATION_PASS_SUFFIX}"))
    return found[0].read_text(encoding="utf-8", errors="replace") if len(found) == 1 else None
