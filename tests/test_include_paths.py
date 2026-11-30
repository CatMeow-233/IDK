from __future__ import annotations

from pathlib import Path

import pytest
from integrity_support import compiled_integrity

from leanc.backends.integrity import INCLUDE_PATH_IS_FILE
from leanc.foundation.status import Outcome, Status
from leanc.rules.c_rules import c_source_violations
from leanc.specs.compile_options import include_path_values
from leanc.specs.loader import load_spec
from leanc.specs.model import Spec
from leanc.toolchain.context import BackendContext, make_context

HEADER_MAP = "include/map.hmap"
HEADER_MAP_BYTES = b"pamh\x01\x00\x00\x00"
SPEC_FILE = "spec.yaml"
SOURCE = "src/safe_array.c"
C23_SOURCE = "#if 0\n#elifndef SAFE_ARRAY_NO_SKEW\n#define SAFE_ARRAY_SKEW 1\n#endif\nint x;\n"


def _with_header_map(example_copy, tmp_path: Path, *, include_dirs: list[str], flags: list[str]) -> BackendContext:
    root = example_copy("safe_array_get")
    (root / HEADER_MAP).write_bytes(HEADER_MAP_BYTES)
    data = load_spec(root / SPEC_FILE).model_dump(mode="json")
    data["sources"]["headers"].append(HEADER_MAP)
    data["sources"]["include_dirs"] = include_dirs
    data["compile"]["flags"] = [*data["compile"]["flags"], *flags]
    return make_context(Spec.model_validate(data), root, tmp_path / "run")


def test_include_path_values_read_every_search_option_spelling():
    flags = ["-Wall", "-Iinc", "-isysteminclude/map.hmap", "-iquotelocal", "-idirafterlate", "--include-directory=dir", "-I"]
    assert include_path_values(flags) == ["inc", "include/map.hmap", "local", "late", "dir"]


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize(
    "include_dirs, flags",
    [([HEADER_MAP, "include"], []), (["include"], [f"-isystem{HEADER_MAP}"])],
)
def test_a_header_map_in_an_include_search_path_is_an_error(example_copy, tmp_path, include_dirs, flags):
    result = compiled_integrity(_with_header_map(example_copy, tmp_path, include_dirs=include_dirs, flags=flags))
    assert result.outcome is Outcome.ERROR and result.status is Status.TOOL_ERROR, result.summary
    assert f"{HEADER_MAP} {INCLUDE_PATH_IS_FILE}" in result.summary


@pytest.mark.usefixtures("needs_clang")
def test_include_directories_that_are_directories_pass(example_copy, tmp_path):
    result = compiled_integrity(_with_header_map(example_copy, tmp_path, include_dirs=["include"], flags=[]))
    assert result.outcome is Outcome.PASS, result.summary


def test_c23_conditionals_in_editable_code_are_a_tool_divergence(example_copy):
    spec = load_spec(example_copy("safe_array_get") / SPEC_FILE)
    found = [violation for violation in c_source_violations(spec, SOURCE, C23_SOURCE) if violation.rule == "TOOL_DIVERGENCE"]
    assert any("#elifndef is a C23 directive" in violation.message for violation in found)
