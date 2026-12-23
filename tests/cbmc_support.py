from __future__ import annotations

import os
import shutil
import stat
from pathlib import Path

import pytest

from leanc.backends.cbmc import execution
from leanc.backends.layout_dump import LAYOUT_DUMP_FLAGS
from leanc.foundation import runner
from leanc.rules.record_census import BUILTIN_RECORD_TAGS
from leanc.specs.model import Spec
from leanc.toolchain.context import BackendContext, make_context
from leanc.toolchain.environment import Toolchain

FIX = Path(__file__).resolve().parent / "fixtures" / "cbmc"
RECORD_LISTING_OPTION = LAYOUT_DUMP_FLAGS[-1]
OWN_RECORD_ENTRY = (
    "\n*** Dumping AST Record Layout\nType: struct {tag}\n\nLayout: <ASTRecordLayout\n"
    "  Size:192\n  DataSize:192\n  Alignment:64\n  FieldOffsets: [0, 32, 64, 128]>\n"
)
OWN_RECORDS_LISTING = "".join(OWN_RECORD_ENTRY.format(tag=tag) for tag in sorted(BUILTIN_RECORD_TAGS))
FOUR_FOR_EVERY_CONSTANT = (
    'case "$last" in */constants/clang_values/*) grep -o "leanc-constant:[0-9]*" "$last" | '
    'while read -r mark; do printf "x: error: %s\\nx: note: expression evaluates to \'4 == -1\'\\n" "$mark"; done >&2; exit 1;; esac\n'
)
PRINT_WITHOUT_COMMENTS = "sed -e 's:/[*].*[*]/::' -e '\\:/[*]:,\\:[*]/:s:.*::' \"$last\""
EMPTY_SYNTAX_TREE = '{"kind": "TranslationUnitDecl"}'
PASSTHROUGH_CLANG = (
    '#!/bin/sh\nprev=\nlisting=\nfor a in "$@"; do case "$a" in */includes/*.txt) : > "$a";; '
    f"-ast-dump=json) echo '{EMPTY_SYNTAX_TREE}'; exit 0;; "
    f'{RECORD_LISTING_OPTION}) listing=1;; esac; '
    '[ "$prev" = "-o" ] && : > "$a"; prev="$a"; last="$a"; done\n'
    f"if [ -n \"$listing\" ]; then cat <<'LISTED'\n{OWN_RECORDS_LISTING}LISTED\nexit 0\nfi\n"
    + FOUR_FOR_EVERY_CONSTANT
    + f'echo "# 1 \\"$last\\""\n{PRINT_WITHOUT_COMMENTS}\n'
)
FAKE_CLANG_VERSION = "clang version 18.1.3"
FAKE_LLVM_VERSION = "LLVM version 18.1.3"
EMPTY_DEBUG_INFO_DUMP = (
    '#!/bin/sh\nfor a in "$@"; do last="$a"; done\n'
    "name=$(printf '%s' \"$last\" | sed -e 's#.*/layouts/[a-z]*/##' -e 's#\\.i\\.o$#.c#')\n"
    "printf '%s:\\tfile format elf64-x86-64\\n\\n.debug_info contents:\\n' \"$last\"\n"
    "printf '0x00000000: Compile Unit: length = 0x00000020, format = DWARF32, version = 0x0005, unit_type = DW_UT_compile, "
    "abbr_offset = 0x0000, addr_size = 0x08 (next unit at 0x00000024)\\n\\n'\n"
    "printf '0x0000000c: DW_TAG_compile_unit\\n              DW_AT_name\\t(\"%s\")\\n"
    "              DW_AT_comp_dir\\t(\"%s\")\\n' \"$name\" '@SNAPSHOT@'\n"
)
SNAPSHOT_PLACEHOLDER = "@SNAPSHOT@"
UNREACHED_WALL_FACTOR = 200
EXECUTABLE = stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH

FUNCTIONS = {
    "arr_get": "int arr_get(const int *arr, size_t len, size_t idx, int *out)",
    "avg": "int avg(int total, int count)",
    "add": "int add(int a, int b)",
    "deref": "int deref(const int *p)",
    "count_zeros": "size_t count_zeros(const int *a, size_t n)",
    "mul_div": "uint64_t mul_div(uint64_t a, uint64_t b)",
    "point_ratio": "int point_ratio(const struct point *p, int k)",
    "array_new": "int array_new(size_t n, size_t size, unsigned char **out)",
    "window_tally": "unsigned window_tally(const unsigned char *table, size_t count)",
}


def make_cbmc_project(
    tmp_path: Path,
    *,
    src: str,
    harness: str,
    function: str,
    compile_defines: list[str] | None = None,
    compile_flags: list[str] | None = None,
    header: str = "cbmc_fx",
    **verification,
) -> BackendContext:
    root = tmp_path / "proj"
    for d in ("include", "src", "harness"):
        (root / d).mkdir(parents=True, exist_ok=True)
    shutil.copyfile(FIX / "include" / f"{header}.h", root / "include" / "cbmc_fx.h")
    shutil.copyfile(FIX / "src" / f"{src}.c", root / "src" / "impl.c")
    shutil.copyfile(FIX / "harness" / f"{harness}.c", root / "harness" / "h.c")
    data = {
        "spec_id": "cbmc-unit",
        "version": 1,
        "title": "cbmc unit test",
        "requirement": "test",
        "target": {"function": function, "signature": FUNCTIONS[function], "returns": {"type": "int"}},
        "sources": {"editable": ["src/impl.c"], "headers": ["include/cbmc_fx.h"], "include_dirs": ["include"]},
        "compile": {"defines": compile_defines or [], "flags": compile_flags or []},
        "verification": {"harness": "harness/h.c", "unwind": 5, "timeout_s": 120, **verification},
        "gates": ["compile", "cbmc"],
    }
    spec = Spec.model_validate(data)
    return make_context(spec, root, tmp_path / "run")


def rewrite_protected(ctx: BackendContext, rel: str, text: str) -> None:
    for root in (ctx.snapshot_dir, ctx.approved_dir):
        (root / rel).write_bytes(text.encode())


def wall_clock_out_of_reach(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runner, "WALL_SECONDS_PER_CPU_SECOND", UNREACHED_WALL_FACTOR)
    monkeypatch.setattr(execution, "GATE_WALL_SECONDS_PER_CPU_SECOND", UNREACHED_WALL_FACTOR)


def _executable(path: Path, text: str) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(path.stat().st_mode | EXECUTABLE)
    return str(path)


def passthrough_clang(ctx: BackendContext) -> str:
    return _executable(ctx.run_dir / "fake-clang" / "clang", PASSTHROUGH_CLANG)


def empty_debug_info_dump(ctx: BackendContext) -> str:
    snapshot = os.path.realpath(ctx.snapshot_dir)
    return _executable(ctx.run_dir / "fake-llvm" / "llvm-dwarfdump", EMPTY_DEBUG_INFO_DUMP.replace(SNAPSHOT_PLACEHOLDER, snapshot))


def _fake_tools(ctx: BackendContext, cbmc: str | None = "/opt/cbmc/bin/cbmc") -> None:
    ctx.tools = Toolchain(
        clang=passthrough_clang(ctx),
        cbmc=cbmc,
        clang_version=FAKE_CLANG_VERSION,
        cbmc_version="5.95.1 (cbmc-5.95.1)" if cbmc else None,
        dwarfdump=empty_debug_info_dump(ctx),
        dwarfdump_version=FAKE_LLVM_VERSION,
    )
