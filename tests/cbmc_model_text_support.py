from __future__ import annotations

import re

from leanc.rules.cbmc_library_models import CBMC_LIBRARY_MODEL_MARKER

MODEL_TEXT_ENCODING = "latin-1"
MODEL_TEXT_END = b"\0"
BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)
LINE_COMMENT_RE = re.compile(r"//[^\n]*")
STRING_LITERAL_RE = re.compile(r'"(\\.|[^"\\])*"')
CHAR_LITERAL_RE = re.compile(r"'(\\.|[^'\\])*'")
CALL_TOKEN_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(")


def model_texts(binary: bytes) -> list[str]:
    markers = list(CBMC_LIBRARY_MODEL_MARKER.finditer(binary))
    texts: list[str] = []
    for index, marker in enumerate(markers):
        end = markers[index + 1].start() if index + 1 < len(markers) else len(binary)
        chunk = binary[marker.start():end]
        terminator = chunk.find(MODEL_TEXT_END)
        texts.append((chunk if terminator == -1 else chunk[:terminator]).decode(MODEL_TEXT_ENCODING))
    return texts


def _code_only(text: str) -> str:
    text = BLOCK_COMMENT_RE.sub(" ", text)
    text = LINE_COMMENT_RE.sub(" ", text)
    text = STRING_LITERAL_RE.sub('""', text)
    return CHAR_LITERAL_RE.sub("''", text)


def call_tokens(binary: bytes) -> frozenset[str]:
    return frozenset(token for text in model_texts(binary) for token in CALL_TOKEN_RE.findall(_code_only(text)))


def models_calling(binary: bytes, functions: frozenset[str]) -> frozenset[str]:
    names = [marker.group(1).decode(MODEL_TEXT_ENCODING) for marker in CBMC_LIBRARY_MODEL_MARKER.finditer(binary)]
    return frozenset(
        name for name, text in zip(names, model_texts(binary)) if functions & set(CALL_TOKEN_RE.findall(_code_only(text).partition("{")[2]))
    )
