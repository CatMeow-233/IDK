from __future__ import annotations

from leanc.backends.cbmc.text_agreement import snapshot_file
from leanc.backends.wp.gate_state import WpGate
from leanc.backends.wp.model_gaps import ModelGap
from leanc.rules.c_text import WORD_RE
from leanc.rules.frama_c_library import ACCEPTED_CONTRACTS, CONTRACTS_SILENT_ABOUT_ERRNO
from leanc.rules.preprocessor import origin_lines

__all__ = ["OTHER_CONTRACT", "SILENT_ABOUT_ERRNO", "library_contract_gaps"]

ERRNO_OF_FRAMA_C = "__fc_errno"
OTHER_CONTRACT = (
    "the proof rests on the contract of {}() in Frama-C's own headers, and nobody compared that contract with the C library (several of them "
    "promise what the C library does not keep); write the part you need as a function of the project"
)
SILENT_ABOUT_ERRNO = "Frama-C's contract of {}() says that a successful call keeps errno, which the C library does not promise; do not read errno here"
RULE_OF_A_CONTRACT = {OTHER_CONTRACT: "library-contract", SILENT_ABOUT_ERRNO: "errno-after-library-call"}


def _first_places(gate: WpGate, annotation_passes: list[str], names: frozenset[str]) -> dict[str, tuple[str, int]]:
    project_file = snapshot_file(gate.ctx)
    places: dict[str, tuple[str, int]] = {}
    for text in annotation_passes:
        for origin, line in zip(origin_lines(text), text.split("\n"), strict=True):
            for word in names.intersection(WORD_RE.findall(line)) if origin else ():
                file = project_file(origin.file)
                if file is not None:
                    places.setdefault(word, (file, origin.line))
    return places


def library_contract_gaps(gate: WpGate, assumed: dict, annotation_passes: list[str]) -> list[ModelGap]:
    named = assumed["library_functions"]
    places = _first_places(gate, annotation_passes, frozenset({*named, ERRNO_OF_FRAMA_C}))
    used = [name for name in named if name in places] if assumed["problem"] else named
    problems = {name: OTHER_CONTRACT for name in used if name not in ACCEPTED_CONTRACTS}
    if ERRNO_OF_FRAMA_C in places:
        problems |= {name: SILENT_ABOUT_ERRNO for name in used if name in CONTRACTS_SILENT_ABOUT_ERRNO}
    return [ModelGap(*places.get(name, (None, None)), problem.format(name), RULE_OF_A_CONTRACT[problem]) for name, problem in problems.items()]
