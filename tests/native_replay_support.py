from __future__ import annotations

from pathlib import Path

from leanc.specs.model import Spec
from leanc.toolchain.context import BackendContext, VerifyOptions, make_context

HEADER = "int twice(int value);\n"
SOURCE = '#include "p.h"\nint twice(int value)\n{\n    return value * 2;\n}\n'
DRIVER = '#include "p.h"\nint main(void)\n{\n    return twice(2) != 4;\n}\n'
HARNESS_START = '#include <assert.h>\n#include <stdlib.h>\n#include "leanc.h"\n#include "p.h"\n'
GATES = ("compile", "sanitizer", "cbmc")


def replay_project(
    tmp_path: Path, harness: str, source: str = SOURCE, header: str = HEADER, gates: tuple[str, ...] = GATES, **verification
) -> BackendContext:
    root = tmp_path / "proj"
    files = {"include/p.h": header, "src/p.c": source, "harness/h.c": HARNESS_START + harness, "tests/t.c": DRIVER}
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
            "sources": {"editable": ["src/p.c"], "headers": ["include/p.h"], "include_dirs": ["include"]},
            "tests": {"driver": "tests/t.c", "cases": [{"name": "a", "args": []}]},
            "verification": {"harness": "harness/h.c", "unwind": 5, "timeout_s": 120, **verification},
            "gates": list(gates),
        }
    )
    return make_context(spec, root, tmp_path / "run", VerifyOptions())
