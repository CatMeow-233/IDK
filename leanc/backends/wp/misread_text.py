from __future__ import annotations

from leanc.backends.cbmc.text_agreement import snapshot_file
from leanc.backends.wp.annotation_agreement import parsed_annotations, project_annotations
from leanc.backends.wp.gate_state import WpGate
from leanc.backends.wp.model_gaps import ModelGap
from leanc.rules.misread_annotations import misread_annotations
from leanc.rules.number_literals import is_rounded_twice_by_frama_c
from leanc.rules.project_tokens import project_tokens

__all__ = ["DOUBLY_ROUNDED_LITERAL", "literals_rounded_twice", "misread_contracts"]

DOUBLY_ROUNDED_LITERAL = (
    "Frama-C rounds the hexadecimal float literal {} to double before it rounds it to float, so WP proves another value than the compiled "
    "program has; write the value with at most 24 significant bits"
)


def literals_rounded_twice(gate: WpGate, codes: list[str]) -> list[ModelGap]:
    tokens = [token for code in codes for token in project_tokens(code, snapshot_file(gate.ctx), code_only=True)]
    return [
        ModelGap(token.origin.file, token.origin.line, DOUBLY_ROUNDED_LITERAL.format(token.text))
        for token in tokens
        if is_rounded_twice_by_frama_c(token.text)
    ]


def misread_contracts(gate: WpGate, preprocessed: str, annotation_pass: str) -> list[ModelGap]:
    annotations = project_annotations(preprocessed, snapshot_file(gate.ctx))
    return [
        ModelGap(annotation.origin.file, annotation.origin.line + contents.count("\n", 0, offset), problem)
        for annotation, contents in zip(annotations, parsed_annotations(annotation_pass, annotations), strict=True)
        for offset, problem in misread_annotations(contents)
    ]
