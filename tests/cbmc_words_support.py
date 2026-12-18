from __future__ import annotations

import json
import subprocess
from enum import Enum
from pathlib import Path
from typing import Any

from leanc.backends.cbmc.symbol_table import SHOW_SYMBOL_TABLE
from leanc.toolchain.tools import find_cbmc, find_clang

TOOL_TIMEOUT_S = 120
VARIABLE = "variable"
PARAMETER = "parameter"
FIELD = "field"
TYPEDEF = "typedef"
SHAPES = {
    VARIABLE: "long {name};\nlong probe_tail;\n",
    PARAMETER: "long probe_f(long {name}) {{ return 1; }}\n",
    FIELD: "struct probe_s {{ long {name}; long tail; }};\nstruct probe_s probe_v;\n",
}
USES = {
    VARIABLE: "long {name};\nlong *probe_p = &{name};\n",
    PARAMETER: "long probe_f(long {name}) {{ return {name}; }}\n",
    FIELD: (
        "struct probe_s {{ long {name}; long tail; }};\n"
        '_Static_assert(sizeof(struct probe_s) == 2 * sizeof(long), "the field is kept");\n'
    ),
}
TYPEDEF_DECLARATION = "typedef struct {{ long a; long b; long c; }} {name};\n{name} probe_v;\n"
TYPEDEF_USE = TYPEDEF_DECLARATION + '_Static_assert(sizeof(probe_v) == 3 * sizeof(long), "the type is kept");\n'
DECLARATIONS = {**SHAPES, TYPEDEF: TYPEDEF_DECLARATION}
COMPILED_USES = {**USES, TYPEDEF: TYPEDEF_USE}
CLANG_BUILD_STANDARD = "-std=c17"
STRUCT_TAG = "tag-probe_s"
TYPEDEF_OBJECT = "probe_v"
STRUCT_TAG_TYPE = "struct_tag"
CBMC_PARSED_EXIT = 0
MESSAGE_TYPE_KEY = "messageType"
MESSAGE_TEXT_KEY = "messageText"
STATUS_MESSAGE = "STATUS-MESSAGE"


class CbmcReading(Enum):
    KEPT = "kept"
    CHANGED = "changed"
    REFUSED = "refused"


def run_tool(argv: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, capture_output=True, text=True, cwd=cwd, timeout=TOOL_TIMEOUT_S, check=False)


def _shown_symbol_table(tmp_path: Path, unit: str) -> subprocess.CompletedProcess[str]:
    (tmp_path / "probe.i").write_text(unit, encoding="utf-8")
    return run_tool([find_cbmc(), "probe.i", *SHOW_SYMBOL_TABLE], tmp_path)


def _parsed_symbols(stdout: str) -> dict[str, Any]:
    tables = [entry["symbolTable"] for entry in json.loads(stdout) if isinstance(entry, dict) and "symbolTable" in entry]
    assert len(tables) == 1
    return tables[0]


def symbols(tmp_path: Path, unit: str) -> dict[str, Any]:
    shown = _shown_symbol_table(tmp_path, unit)
    assert shown.returncode == CBMC_PARSED_EXIT, shown.stdout + shown.stderr
    return _parsed_symbols(shown.stdout)


def cbmc_remarks(tmp_path: Path, unit: str) -> list[str]:
    shown = _shown_symbol_table(tmp_path, unit)
    assert shown.returncode == CBMC_PARSED_EXIT, shown.stdout + shown.stderr
    assert shown.stderr == ""
    return [
        entry[MESSAGE_TEXT_KEY]
        for entry in json.loads(shown.stdout)
        if isinstance(entry, dict) and entry.get(MESSAGE_TYPE_KEY, STATUS_MESSAGE) != STATUS_MESSAGE
    ]


def refused_by_cbmc(tmp_path: Path, unit: str) -> bool:
    return _shown_symbol_table(tmp_path, unit).returncode != CBMC_PARSED_EXIT


def base_names(table: dict[str, Any]) -> set[str]:
    return {symbol["baseName"] for symbol in table.values()}


def field_names(table: dict[str, Any]) -> list[str]:
    components = table[STRUCT_TAG]["type"]["namedSub"]["components"]["sub"]
    return [component["namedSub"]["name"]["id"] for component in components]


def _keeps(table: dict[str, Any], shape: str, name: str) -> bool:
    if shape == FIELD:
        return name in field_names(table)
    if shape == TYPEDEF:
        return TYPEDEF_OBJECT in table and table[TYPEDEF_OBJECT]["type"]["id"] == STRUCT_TAG_TYPE
    return name in base_names(table)


def kept_by_cbmc(tmp_path: Path, shape: str, name: str) -> bool:
    return _keeps(symbols(tmp_path, DECLARATIONS[shape].format(name=name)), shape, name)


def cbmc_reading(tmp_path: Path, shape: str, name: str) -> CbmcReading:
    shown = _shown_symbol_table(tmp_path, DECLARATIONS[shape].format(name=name))
    if shown.returncode != CBMC_PARSED_EXIT:
        return CbmcReading.REFUSED
    return CbmcReading.KEPT if _keeps(_parsed_symbols(shown.stdout), shape, name) else CbmcReading.CHANGED


def kept_by_clang(tmp_path: Path, shape: str, name: str) -> bool:
    (tmp_path / "probe.c").write_text(COMPILED_USES[shape].format(name=name), encoding="utf-8")
    return run_tool([find_clang(), CLANG_BUILD_STANDARD, "-fsyntax-only", "probe.c"], tmp_path).returncode == 0
