from __future__ import annotations

import re
from bisect import bisect_left, bisect_right
from collections.abc import Callable
from typing import NamedTuple

from leanc.backends.wp.annotation_pass import annotation_spans
from leanc.lang.preprocessed_text import without_comments
from leanc.rules.preprocessor import Origin, flagged_linemarker, linemarker
from leanc.rules.project_tokens import Token, project_tokens

__all__ = [
    "EXPANSION_FLAGS",
    "Annotation",
    "annotation_tokens",
    "annotations_to_expand",
    "expanded_annotations",
    "parsed_annotations",
    "project_annotations",
]

EXPANSION_FLAGS = ("-w", "-P", "-C", "-x", "c")
OPENER_LENGTH = len("/*@")
CLOSER = "*/"
BACKSLASH = "\\"
BACKSLASH_WORD = "__ANNOT_BACKSLASH__"
START_WORD = "leanc_annotation_start"
END_WORD = "leanc_annotation_end"
_EXPANDED_RE = re.compile(rf"^{START_WORD}$(.*?)^{END_WORD}$", re.MULTILINE | re.DOTALL)
_MACRO_LINE_RE = re.compile(r"^#(?:define|undef) (?!assert\b).*", re.MULTILINE)
_LOGIC_BACKSLASH_RE = re.compile(r"""//[^\n]*|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|(\\)""", re.DOTALL)
_HASH_LINE_RE = re.compile(r"^#.*", re.MULTILINE)


class Annotation(NamedTuple):
    index: int
    span: slice
    origin: Origin


def _contents(text: str, span: slice) -> str:
    return text[span][OPENER_LENGTH:].removesuffix(CLOSER)


def project_annotations(preprocessed: str, project_file: Callable[[str], str | None]) -> list[Annotation]:
    markers = [
        (line.end() + 1, linemarker(line.group()))
        for line in _HASH_LINE_RE.finditer(without_comments(preprocessed))
        if flagged_linemarker(line.group()) is not None
    ]
    starts = [start for start, _ in markers]
    found: list[Annotation] = []
    for index, span in enumerate(annotation_spans(preprocessed, macro_lines=True)):
        start, marker = markers[bisect_right(starts, span.start) - 1]
        file = project_file(marker.file)
        if file is not None:
            found.append(Annotation(index, span, Origin(file, marker.line + preprocessed.count("\n", start, span.start))))
    return found


def annotations_to_expand(preprocessed: str, annotations: list[Annotation]) -> str:
    pieces = [(line.start(), line.group()) for line in _MACRO_LINE_RE.finditer(without_comments(preprocessed))]
    for _, span, _ in annotations:
        contents = _LOGIC_BACKSLASH_RE.sub(lambda found: BACKSLASH_WORD if found[1] else found[0], _contents(preprocessed, span))
        pieces.append((span.start, f"{START_WORD}\n{contents}\n{END_WORD}"))
    return "".join(f"{piece}\n" for _, piece in sorted(pieces))


def expanded_annotations(expansion: str) -> list[str]:
    return [found[1].replace(BACKSLASH_WORD, BACKSLASH) for found in _EXPANDED_RE.finditer(expansion)]


def parsed_annotations(annotation_pass: str, annotations: list[Annotation]) -> list[str]:
    spans = annotation_spans(annotation_pass, macro_lines=False)
    return [_contents(annotation_pass, spans[annotation.index]) for annotation in annotations]


def annotation_tokens(annotations: list[Annotation], read: list[str], code: list[Token]) -> list[Token]:
    starts = [token.start for token in code]
    tokens: list[Token] = []
    for (_, span, origin), text in zip(annotations, read):
        tokens.append(Token.spelled(f"<annotation after token {bisect_left(starts, span.stop)}>", origin))
        tokens += [word._replace(origin=origin) for word in project_tokens(text, str, directive_lines=False)]
    return tokens
