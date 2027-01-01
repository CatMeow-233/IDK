from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import pytest

from leanc.backends.cbmc import gate as cbmc_gate
from leanc.backends.cbmc import native_paths
from leanc.backends.cbmc.assumptions import NATIVE_REPLAY_LABEL
from leanc.backends.cbmc.native_replay import DETAIL_KEY
from leanc.foundation.models import StageResult
from leanc.specs.model import Spec
from leanc.toolchain.context import BackendContext, VerifyOptions, make_context

HEADER = "int twice(int value);\n"
SOURCE = '#include "p.h"\nint twice(int value)\n{\n    return value * 2;\n}\n'
DRIVER = '#include "p.h"\nint main(void)\n{\n    return twice(2) != 4;\n}\n'
HARNESS_START = '#include <assert.h>\n#include <stdlib.h>\n#include "leanc.h"\n#include "p.h"\n'
GATES = ("compile", "sanitizer", "cbmc")
SIMPLE = """int main(void)
{
    int value = nondet_int();
    LEANC_ASSUME(value > 0 && value < 9);
    int doubled = twice(value);
    LEANC_REACH("called");
    assert(doubled == value + value);
    return 0;
}
"""
ONLY_IN_THE_BUILD = """#include "p.h"
static const double limits[3] = { 10.0, 250.0, 1e300 * 1e300 };
int twice(int value)
{
    union { double number; unsigned long bits; } change;
    change.number = limits[value % 3] - limits[2];
    return value * 2 + (int)(change.bits >> 63) * (value % 3 == 2);
}
"""
BIASED_HEADER = HEADER + "extern int _end;\n#define BIAS (_end - 5)\n"
BIASED_SOURCE = '#include "p.h"\nint twice(int value)\n{\n    return value * 2 + (value == 7 ? BIAS : 0);\n}\n'
OWN_END = "int _end = 5;\n"
ONE_SOURCE: Mapping[str, str] = {}


def replay_project(
    tmp_path: Path,
    harness: str,
    source: str = SOURCE,
    header: str = HEADER,
    gates: tuple[str, ...] = GATES,
    flags: tuple[str, ...] = (),
    more_sources: Mapping[str, str] = ONE_SOURCE,
    **verification,
) -> BackendContext:
    root = tmp_path / "proj"
    files = {"include/p.h": header, "src/p.c": source, "harness/h.c": HARNESS_START + harness, "tests/t.c": DRIVER, **more_sources}
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    spec = Spec.model_validate(
        {
            "spec_id": "native-replay",
            "version": 1,
            "title": "native replay",
            "requirement": "test",
            "target": {"function": "twice", "signature": "int twice(int value)", "returns": {"type": "int"}},
            "sources": {"editable": ["src/p.c", *more_sources], "headers": ["include/p.h"], "include_dirs": ["include"]},
            "compile": {"flags": list(flags)},
            "tests": {"driver": "tests/t.c", "cases": [{"name": "a", "args": []}]},
            "verification": {"harness": "harness/h.c", "unwind": 5, "timeout_s": 120, **verification},
            "gates": list(gates),
        }
    )
    return make_context(spec, root, tmp_path / "run", VerifyOptions())


def ask_for_blocks_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cbmc_gate, "_ask_for_both_values_of_every_condition", lambda *_: None)


def change_the_text_of_cbmc(monkeypatch: pytest.MonkeyPatch, old: str, new: str) -> None:
    written = native_paths.with_looks_in_the_harness

    def with_another_text(*arguments) -> tuple[str, ...]:
        units = written(*arguments)
        (at,) = [at for at, unit in enumerate(units[:2]) if old in Path(unit).read_text(encoding="utf-8")]
        other = Path(units[at]).with_name("other.i")
        other.write_text(Path(units[at]).read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
        return (*units[:at], str(other), *units[at + 1 :])

    monkeypatch.setattr(native_paths, "with_looks_in_the_harness", with_another_text)


def replayed(result: StageResult) -> dict:
    return result.details[DETAIL_KEY]


def statement(result: StageResult) -> str:
    return next(text for text in result.details["assumptions"] if text.startswith(NATIVE_REPLAY_LABEL))
