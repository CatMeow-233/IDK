from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import yaml
from spec_inductive_support import (
    EXAMPLES,
    SAFE_ARRAY_TARGET,
    inductive_section,
    spec_data,
)

from leanc.backends.wp.argv import (
    shell_unsafe_preprocessor_argument,
    shell_unsafe_temp_dir,
)
from leanc.foundation.errors import SpecError
from leanc.specs.loader import parse_spec_text
from leanc.specs.model import Spec

TRAILING_NEWLINE = "\n"
LOOP_EXAMPLE = EXAMPLES / "loop_unwind" / "spec.yaml"
WP_EXAMPLE = EXAMPLES / "wp_safe_array_get" / "spec.yaml"
LEAN_EXAMPLE = EXAMPLES / "lean_clamp" / "spec.yaml"
SAFE_ARRAY_EXAMPLE = EXAMPLES / "safe_array_get" / "spec.yaml"
NOT_A_C_IDENTIFIER = "not a C identifier"
NOT_A_LEAN_IDENTIFIER = "not a Lean identifier"
UNWINDSET_KEY_SHAPE = "unwindset key must look like"
INVALID_PROVER = "invalid prover name"
SHELL_SAFE_DEFINE = "LEANC_WHOLE_NAME_PROBE"
SHELL_SAFE_TEMP_DIR = Path("/tmp/leanc-whole-name-probe")
SHELL_SAFE_INCLUDE_DIR = "include"


def _target_function(data: dict[str, Any], suffix: str) -> None:
    data["target"]["function"] += suffix


def _claimed_function(data: dict[str, Any], suffix: str) -> None:
    data["inductive"] = inductive_section(functions=[SAFE_ARRAY_TARGET, SAFE_ARRAY_TARGET + "_helper" + suffix])


def _unwindset_key(data: dict[str, Any], suffix: str) -> None:
    bounds = data["verification"]["unwindset"]
    first = next(iter(bounds))
    bounds[first + suffix] = bounds.pop(first)


def _unwindset_function(data: dict[str, Any], suffix: str) -> None:
    data["verification"]["unwindset"] = {f"main{suffix}": 3}


def _prover(data: dict[str, Any], suffix: str) -> None:
    data["wp"]["provers"][0] += suffix


def _lean_statement(data: dict[str, Any], suffix: str) -> None:
    data["lean"]["theorems"][0]["statement"] += suffix


def _lean_proof(data: dict[str, Any], suffix: str) -> None:
    data["lean"]["theorems"][0]["proof"] += suffix


def _spec_id(data: dict[str, Any], suffix: str) -> None:
    data["spec_id"] += suffix


def _parameter_name(data: dict[str, Any], suffix: str) -> None:
    data["target"]["params"][0]["name"] += suffix


CHECKED_NAMES: list[tuple[str, Path, Callable[[dict[str, Any], str], None], str, str]] = [
    ("target_function", SAFE_ARRAY_EXAMPLE, _target_function, "target.function", NOT_A_C_IDENTIFIER),
    ("claimed_function", SAFE_ARRAY_EXAMPLE, _claimed_function, "inductive.functions", NOT_A_C_IDENTIFIER),
    ("unwindset_key", LOOP_EXAMPLE, _unwindset_key, "verification.unwindset", UNWINDSET_KEY_SHAPE),
    ("unwindset_function", LOOP_EXAMPLE, _unwindset_function, "verification.unwindset", UNWINDSET_KEY_SHAPE),
    ("prover", WP_EXAMPLE, _prover, "wp.provers", INVALID_PROVER),
    ("lean_statement", LEAN_EXAMPLE, _lean_statement, "lean.theorems.0.statement", NOT_A_LEAN_IDENTIFIER),
    ("lean_proof", LEAN_EXAMPLE, _lean_proof, "lean.theorems.0.proof", NOT_A_LEAN_IDENTIFIER),
]
NAMES_STILL_ACCEPTED_WITH_A_TRAILING_NEWLINE: list[
    tuple[str, Path, Callable[[dict[str, Any], str], None], Callable[[Spec], str]]
] = [
    ("spec_id", SAFE_ARRAY_EXAMPLE, _spec_id, lambda spec: spec.spec_id),
    ("parameter_name", SAFE_ARRAY_EXAMPLE, _parameter_name, lambda spec: spec.target.params[0].name),
]


def _spec_text(path: Path, mutate: Callable[[dict[str, Any], str], None], suffix: str) -> str:
    data = spec_data(path)
    mutate(data, suffix)
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True)


@pytest.mark.parametrize(("path", "mutate"), [(path, mutate) for _, path, mutate, _, _ in CHECKED_NAMES],
                         ids=[name for name, *_ in CHECKED_NAMES])
def test_the_clean_name_loads(path, mutate):
    assert isinstance(parse_spec_text(_spec_text(path, mutate, "")), Spec)


@pytest.mark.parametrize(("path", "mutate", "field", "message"),
                         [(path, mutate, field, message) for _, path, mutate, field, message in CHECKED_NAMES],
                         ids=[name for name, *_ in CHECKED_NAMES])
def test_a_trailing_newline_is_not_part_of_a_valid_name(path, mutate, field, message):
    with pytest.raises(SpecError) as refusal:
        parse_spec_text(_spec_text(path, mutate, TRAILING_NEWLINE))
    assert f"{field}: Value error, {message}" in str(refusal.value)


@pytest.mark.parametrize(("path", "mutate", "stored"),
                         [(path, mutate, stored) for _, path, mutate, stored in NAMES_STILL_ACCEPTED_WITH_A_TRAILING_NEWLINE],
                         ids=[name for name, *_ in NAMES_STILL_ACCEPTED_WITH_A_TRAILING_NEWLINE])
def test_known_gap_spec_id_and_parameter_names_still_accept_a_trailing_newline(path, mutate, stored):
    assert stored(parse_spec_text(_spec_text(path, mutate, TRAILING_NEWLINE))).endswith(TRAILING_NEWLINE)


def _frama_c_preprocessor_context(include_dirs: list[str], defines: list[str]) -> SimpleNamespace:
    return SimpleNamespace(spec=SimpleNamespace(sources=SimpleNamespace(include_dirs=include_dirs),
                                                compile=SimpleNamespace(defines=defines)))


@pytest.mark.parametrize("suffix", ["", TRAILING_NEWLINE], ids=["clean", "trailing_newline"])
def test_a_define_with_a_trailing_newline_is_not_passed_to_frama_c_s_shell(suffix):
    data = spec_data(WP_EXAMPLE)
    data.setdefault("compile", {})["defines"] = [SHELL_SAFE_DEFINE + suffix]
    problem = shell_unsafe_preprocessor_argument(SimpleNamespace(spec=Spec.model_validate(data)))
    if suffix:
        assert problem is not None and problem.startswith(f"define {SHELL_SAFE_DEFINE + suffix!r}")
    else:
        assert problem is None


@pytest.mark.parametrize("suffix", ["", TRAILING_NEWLINE], ids=["clean", "trailing_newline"])
def test_an_include_directory_with_a_trailing_newline_is_not_passed_to_frama_c_s_shell(suffix):
    problem = shell_unsafe_preprocessor_argument(_frama_c_preprocessor_context([SHELL_SAFE_INCLUDE_DIR + suffix], []))
    if suffix:
        assert problem is not None and problem.startswith(f"include directory {SHELL_SAFE_INCLUDE_DIR + suffix!r}")
    else:
        assert problem is None


def test_a_spec_cannot_carry_an_include_directory_with_a_trailing_newline():
    data = spec_data(WP_EXAMPLE)
    data["sources"]["include_dirs"] = [SHELL_SAFE_INCLUDE_DIR + TRAILING_NEWLINE]
    with pytest.raises(SpecError, match="path has a control character"):
        parse_spec_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True))


@pytest.mark.parametrize("suffix", ["", TRAILING_NEWLINE], ids=["clean", "trailing_newline"])
def test_a_temporary_directory_with_a_trailing_newline_is_not_passed_to_frama_c_s_shell(suffix):
    path = Path(str(SHELL_SAFE_TEMP_DIR) + suffix)
    problem = shell_unsafe_temp_dir(path)
    if suffix:
        assert problem is not None and repr(str(path)) in problem
    else:
        assert problem is None
