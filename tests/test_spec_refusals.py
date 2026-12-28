from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from leanc.foundation.errors import SpecError
from leanc.specs.loader import MAX_SPEC_BYTES, diff_spec_dicts, load_spec, parse_spec_text

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
C_SPEC = "safe_array_get"
LEAN_SPEC = "lean_clamp"
CPP = {"name": "cpp", "standard": "c++20"}
CPP_SOURCES = {"editable": ["src/safe_array.cpp"]}
REFUSED: list[tuple[str, dict[str, Any], str]] = [
    (C_SPEC, {"spec_id": "Bad ID"}, "spec_id must match"),
    (C_SPEC, {"language": {"name": "cpp"}}, "language 'cpp' does not match standard 'c17'"),
    (C_SPEC, {"target": {"function": "get()"}}, r"target.function: .*not a C identifier: 'get\(\)'"),
    (C_SPEC, {"target": {"params": [{"name": "a-b", "type": "int"}]}}, "target.params.0.name: .*not a C identifier: 'a-b'"),
    (C_SPEC, {"sources": CPP_SOURCES}, r"editable sources must be C \(.c\) files"),
    (C_SPEC, {"language": CPP, "gates": ["compile"]}, r"editable sources must be C\+\+"),
    (C_SPEC, {"verification": None}, "gate 'cbmc' requires a 'verification' section"),
    (C_SPEC, {"verification": {"unwindset": {"main.": 3}}}, "unwindset key must look like"),
    (C_SPEC, {"verification": {"unwindset": {"main.00": 3}}}, "unwindset key must look like"),
    (C_SPEC, {"verification": {"unwindset": {"main.loop": 3}}}, "unwindset key must look like"),
    (C_SPEC, {"verification": {"unwindset": {"1:main.0": 3}}}, "unwindset key must look like"),
    (C_SPEC, {"verification": {"unwindset": {"main": 0}}}, "unwindset bound out of range"),
    (C_SPEC, {"verification": {"unwindset": {"main.0": 0}}}, "unwindset bound out of range"),
    (C_SPEC, {"language": CPP, "sources": CPP_SOURCES}, r"gate 'cbmc' is not available for C\+\+"),
    (C_SPEC, {"language": CPP, "sources": CPP_SOURCES, "gates": ["wp"]}, "supports C only"),
    (C_SPEC, {"wp": {"provers": ["alt-ergo", "z3 --version"]}}, "invalid prover name 'z3 --version'"),
    (C_SPEC, {"gates": ["compile", "lean"]}, "gate 'lean' requires a 'lean' section"),
    (C_SPEC, {"tests": {"driver": None}}, "gate 'sanitizer' requires tests.driver"),
    (C_SPEC, {"tests": {"cases": []}}, "gate 'sanitizer' requires at least one test case"),
    (C_SPEC, {"tests": {"cases": [{"name": "a"}, {"name": "a"}]}}, "duplicate test case names"),
    (LEAN_SPEC, {"lean": {"proofs": ["lean/Proofs.txt"]}}, "Lean files must end in .lean"),
    (LEAN_SPEC, {"lean": {"theorems": [{"name": "t", "statement": "A.b c", "proof": "P"}]}}, "not a Lean identifier: 'A.b c'"),
]


def _merged(base: dict[str, Any], changes: dict[str, Any]) -> dict[str, Any]:
    nested = {key: _merged(base[key], value) for key, value in changes.items() if isinstance(value, dict) and base.get(key)}
    return {**base, **changes, **nested}


@pytest.mark.parametrize("example, changes, message", REFUSED, ids=[message[:40] for _, _, message in REFUSED])
def test_a_spec_with_one_unusable_value_is_refused(example, changes, message):
    base = yaml.safe_load((EXAMPLES / example / "spec.yaml").read_text())
    assert parse_spec_text(json.dumps(base), source="spec.json")
    with pytest.raises(SpecError, match=message):
        parse_spec_text(json.dumps(_merged(base, changes)), source="spec.json")


@pytest.mark.parametrize(
    "text, message",
    [("#" * (MAX_SPEC_BYTES + 1), "spec too large"), ("- leanc_spec\n", "top level must be a mapping")],
    ids=["large", "list"],
)
def test_a_document_that_is_no_spec_is_refused(text, message):
    with pytest.raises(SpecError, match=message):
        parse_spec_text(text)


def test_a_spec_file_that_cannot_be_read_as_itself_is_refused(tmp_path):
    (tmp_path / "link.yaml").symlink_to(EXAMPLES / C_SPEC / "spec.yaml")
    (tmp_path / "latin1.yaml").write_bytes(b"title: J\xfcrgen\n")
    for name, message in (("link", "must not be a symbolic link"), ("latin1", "not valid UTF-8"), ("none", "cannot read spec")):
        with pytest.raises(SpecError, match=message):
            load_spec(tmp_path / f"{name}.yaml")


def test_the_shown_difference_names_every_added_removed_and_changed_value():
    old = {"kept": 1, "removed": 2, "nested": {"unwind": 9, "gone": 0}}
    new = {"kept": 1, "added": 3, "nested": {"unwind": 2, "new": 5}}
    assert diff_spec_dicts(old, new) == [
        "+ added: 3", "- nested.gone", "+ nested.new: 5", "~ nested.unwind: 9 -> 2", "- removed",
    ]
