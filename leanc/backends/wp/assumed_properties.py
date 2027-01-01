from __future__ import annotations

import os
import re
from dataclasses import asdict, dataclass
from typing import Any

from leanc.backends.cbmc.preprocess import pinned_build_time
from leanc.backends.wp.argv import build_property_report_argv
from leanc.backends.wp.gate_state import WpGate
from leanc.backends.wp.installation import framac_share_dir
from leanc.lang.c_lexer import CSource
from leanc.rules.acsl import find_annotations
from leanc.rules.preprocessor import identifiers, origin_lines

NOTHING_TO_REPORT = "--- No status to report"
SUMMARY_TITLE = "--- Status Report Summary"

_REPORT_ITEM_RE = re.compile(
    r"^--- (?:Global Properties|Properties of Function '(?P<function>[^'\n]+)')$"
    r"|^\[ Extern\s*\] (?P<label>[^\n]+)\n(?P<text>(?: {12}[^\n]*\n)+?) {12}Unverifiable but considered Valid\.$",
    re.MULTILINE,
)
_ASSUMED_TOTAL_RE = re.compile(r"^\s*(\d+) Considered valid$", re.MULTILINE)
_LABEL_NAME_RE = re.compile(r"^\w+ '(\w+)'")
_INLINE_ASSEMBLY_RE = re.compile(r"\b(?:asm|__asm__|__asm)\b")
_FUNCTION_RE = re.compile(r"(?<![\\\w])([A-Za-z_]\w*)\s*\(")
_VARIADIC_COPY_RE = re.compile(r"_va_\d+$")
_IMPORT_WITH_LOADER_RE = re.compile(r"(?:\A|(?<=[;{}]))\s*import\b([^;]*(?<!:):(?!:)[^;]*);")


@dataclass(frozen=True)
class AssumedProperty:
    function: str | None
    label: str
    text: str

    @property
    def name(self) -> str | None:
        named = _LABEL_NAME_RE.match(self.label)
        return self.function or (named.group(1) if named else None)


def parse_property_report(report: str) -> list[AssumedProperty] | None:
    function: str | None = None
    found: list[AssumedProperty] = []
    for item in _REPORT_ITEM_RE.finditer(report):
        if item["label"] is None:
            function = item["function"]
        else:
            found.append(AssumedProperty(function, item["label"].strip(), " ".join(item["text"].split())))
    return found if len(found) == _reported_total(report) else None


def _reported_total(report: str) -> int | None:
    if NOTHING_TO_REPORT in report:
        return 0
    _, summary, totals = report.partition(SUMMARY_TITLE)
    if not summary:
        return None
    total = _ASSUMED_TOTAL_RE.search(totals)
    return int(total.group(1)) if total else 0


def imported_modules(annotation_passes: list[str]) -> list[str]:
    annotations = [annotation.body for text in annotation_passes for annotation in find_annotations(text)]
    found = [" ".join(module.split()) for body in annotations for module in _IMPORT_WITH_LOADER_RE.findall(body)]
    return list(dict.fromkeys(found))


def inline_assembly(annotation_passes: list[str]) -> list[str]:
    places: list[str] = []
    for text in annotation_passes:
        source, origins = CSource(text), origin_lines(text)
        for word in _INLINE_ASSEMBLY_RE.finditer(source.code_nodirectives):
            origin = origins[source.line_of(word.start()) - 1]
            places.append(f"{origin.file}:{origin.line}")
    return list(dict.fromkeys(places))


class _FramaCHeaders:
    def __init__(self, gate: WpGate, annotation_passes: list[str]):
        share = framac_share_dir(gate.fc) + "/"
        editable = {str(gate.snapshot / os.path.normpath(rel)) for rel in gate.spec.sources.editable}
        in_share: list[str] = []
        elsewhere: list[str] = []
        for text in annotation_passes:
            for origin, line in zip(origin_lines(text), text.split("\n"), strict=True):
                path = str(gate.snapshot / origin.file) if origin else None
                if path is not None and path not in editable:
                    (in_share if path.startswith(share) else elsewhere).append(line)
        self.functions = frozenset(_FUNCTION_RE.findall("\n".join(in_share)))
        self.names_of_their_own = identifiers("\n".join(in_share)) - identifiers("\n".join(elsewhere))

    def functions_among(self, listed: list[AssumedProperty]) -> list[str]:
        named = dict.fromkeys(item.function for item in listed if item.function)
        written = [name if name in self.functions else _VARIADIC_COPY_RE.sub("", name) for name in named]
        return list(dict.fromkeys(name for name in written if name in self.functions))


def list_assumed_properties(gate: WpGate, annotation_passes: list[str]) -> dict[str, Any]:
    argv = build_property_report_argv(gate.ctx, gate.fc, gate.enum_types)
    env = {"TMPDIR": str(gate.work), **pinned_build_time(gate.ctx)}
    proc = gate.invoke("wp-assumed-properties", "frama-c", argv, gate.limits, env)
    listed = parse_property_report(proc.stdout) if proc.ok and not proc.output_truncated else None
    headers = _FramaCHeaders(gate, annotation_passes)
    if listed is None:
        reason = proc.error or ("it timed out" if proc.timed_out else f"exit {proc.exit_code}, no complete report")
        return {"problem": reason, "library_functions": sorted(headers.functions)}
    of_frama_c = headers.names_of_their_own
    return {
        "problem": None,
        "imported_modules": imported_modules(annotation_passes),
        "inline_assembly": inline_assembly(annotation_passes),
        "library_functions": headers.functions_among(listed),
        "project": [asdict(item) for item in listed if item.name not in of_frama_c],
        "frama_c_headers": [asdict(item) for item in listed if item.name in of_frama_c],
    }
