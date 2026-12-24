from __future__ import annotations

import subprocess

from leanc.backends.syntax_trees import AST_DUMP_FLAGS
from leanc.lang.clang_ast import KIND_KEY, PLACE_KEY, RECORD_DECL, TYPEDEF_DECL, placed_declarations
from leanc.rules.gap_kinds import GapKind
from leanc.rules.unmodelled_c import unmodelled_code
from leanc.toolchain.tools import find_clang

UNIT = "unit.c"


def syntax_tree(tmp_path, text: str, name: str = UNIT) -> list[dict]:
    (tmp_path / name).write_text(text)
    proc = subprocess.run([find_clang(), "-w", "-std=gnu17", *AST_DUMP_FLAGS, name], cwd=tmp_path, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    return [
        node
        for node in placed_declarations(proc.stdout)
        if node[PLACE_KEY][0] == name or node[KIND_KEY] in (RECORD_DECL, TYPEDEF_DECL)
    ]


def problems_at_lines(tmp_path, text: str) -> list[tuple[int, GapKind]]:
    found = unmodelled_code({UNIT: syntax_tree(tmp_path, text)})
    return [(text[: item.offset].count("\n") + 1, GapKind(item.problem, item.rule_id)) for item in found]
