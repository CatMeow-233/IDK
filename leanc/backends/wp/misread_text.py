from __future__ import annotations

from leanc.backends.cbmc.text_agreement import snapshot_file
from leanc.backends.wp.annotation_agreement import parsed_annotations, project_annotations
from leanc.backends.wp.gate_state import WpGate
from leanc.backends.wp.model_gaps import ModelGap
from leanc.rules.misread_annotations import DOUBLY_ROUNDED_LITERAL, DOUBLY_ROUNDED_RULE_ID, misread_annotations
from leanc.rules.number_literals import is_rounded_twice_by_frama_c
from leanc.rules.project_tokens import project_tokens

__all__ = ["literals_rounded_twice", "misread_contracts"]


def literals_rounded_twice(gate: WpGate, codes: list[str]) -> list[ModelGap]:
    tokens = [token for code in codes for token in project_tokens(code, snapshot_file(gate.ctx), code_only=True)]
    return [
        ModelGap(token.origin.file, token.origin.line, DOUBLY_ROUNDED_LITERAL.format(token.text), DOUBLY_ROUNDED_RULE_ID)
        for token in tokens
        if is_rounded_twice_by_frama_c(token.text)
    ]


def misread_contracts(gate: WpGate, preprocessed: str, annotation_pass: str) -> list[ModelGap]:
    annotations = project_annotations(preprocessed, snapshot_file(gate.ctx))
    return [
        ModelGap(annotation.origin.file, annotation.origin.line + contents.count("\n", 0, offset), problem, rule_id)
        for annotation, contents in zip(annotations, parsed_annotations(annotation_pass, annotations), strict=True)
        for offset, problem, rule_id in misread_annotations(contents)
    ]
