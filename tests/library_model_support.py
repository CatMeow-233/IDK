from __future__ import annotations

import subprocess
from pathlib import Path

from leanc.backends.cbmc.library_models import called_library_functions, library_models
from leanc.backends.cbmc.object_sizes import ObjectSizes, object_sizes
from leanc.backends.cbmc.symbol_table import SHOW_SYMBOL_TABLE, SymbolTable, parse_symbol_table
from leanc.toolchain.tools import find_cbmc

TOOL_TIMEOUT_S = 480


def run_tool(argv: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=TOOL_TIMEOUT_S, check=False)


def symbol_table(directory: Path, *arguments: str) -> SymbolTable:
    table = parse_symbol_table(run_tool([str(find_cbmc()), *arguments, *SHOW_SYMBOL_TABLE], directory).stdout)
    assert not isinstance(table, str), table
    return table


def models_text(table: SymbolTable, objects: ObjectSizes | None = None) -> str:
    called, defined = called_library_functions([table])
    models = library_models(
        called, defined, malloc_may_fail=False, own_allocators=False, objects=lambda: objects or object_sizes([table])
    )
    return "" if models is None else models.text
