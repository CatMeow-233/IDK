from __future__ import annotations

import subprocess
from pathlib import Path

from leanc.backends.cbmc.record_layouts import DEBUG_INFO_FLAGS
from leanc.backends.cbmc.symbol_records import cbmc_records
from leanc.backends.cbmc.symbol_table import SHOW_SYMBOL_TABLE, parse_symbol_table
from leanc.backends.dwarf_records import DEBUG_INFO_ARGS, ClangRecords, DwarfDumpError, clang_records
from leanc.rules.record_layout import BITS_PER_BYTE, Record, RecordSet
from leanc.specs.model import Spec
from leanc.toolchain.context import BackendContext, make_context
from leanc.toolchain.environment import toolchain

CLANG_STANDARD = "-std=c17"
CBMC_STANDARD = "--c11"
UNIT = "unit.c"
OBJECT = "unit.o"
TOOL_TIMEOUT_S = 120
HEADER_FILE = "include/w.h"
SOURCE_FILE = "src/w.c"
HARNESS_FILE = "harness/w_harness.c"
SIGNATURE = "unsigned w_tally(const unsigned char *table, size_t count)"
PLAIN_HEADER = "#ifndef W_H\n#define W_H\n#include <stddef.h>\nunsigned w_tally(const unsigned char *table, size_t count);\n#endif\n"
HARNESS = (
    '#include <assert.h>\n#include <stddef.h>\n#include "leanc.h"\n#include "w.h"\n'
    "int main(void)\n{\n    unsigned char table[4];\n    size_t count = nondet_size_t();\n    LEANC_ASSUME(count <= 4);\n"
    "    for (size_t i = 0; i < 4; i++) {\n        table[i] = nondet_uchar();\n    }\n"
    '    unsigned total = w_tally(table, count);\n    LEANC_REACH("called");\n    assert(total <= 4u * 255u);\n    return 0;\n}\n'
)
TALLY_BODY = (
    "unsigned w_tally(const unsigned char *table, size_t count)\n{\n    unsigned char window[4] = {0, 0, 0, 0};\n"
    "    unsigned total = 0;\n    if (count > 4) {\n        return 0;\n    }\n"
    "    for (size_t i = 0; i < count; i++) {\n        window[i] = table[i];\n    }\n"
    "    if (count == 4 && table[0] == 0xA7) {\n        window[@INDEX@] = 0;\n    }\n"
    "    for (size_t i = 0; i < count; i++) {\n        total += window[i];\n    }\n    return total;\n}\n"
)
INDEX_PLACEHOLDER = "@INDEX@"
SAFE_INDEX = "0"


def tally_source(declarations: str, index: str = SAFE_INDEX) -> str:
    return f'#include "w.h"\n{declarations}\n{TALLY_BODY.replace(INDEX_PLACEHOLDER, index)}'


def layout_project(
    tmp_path: Path,
    *,
    source: str,
    header: str = PLAIN_HEADER,
    harness: str = HARNESS,
    flags: tuple[str, ...] = (),
    standard: str = "c17",
    more_sources: tuple[tuple[str, str], ...] = (),
) -> BackendContext:
    root = tmp_path / "proj"
    for name, text in ((HEADER_FILE, header), (SOURCE_FILE, source), (HARNESS_FILE, harness), *more_sources):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    data = {
        "spec_id": "record-layout-unit",
        "version": 1,
        "title": "record layout unit test",
        "requirement": "test",
        "language": {"name": "c", "standard": standard},
        "target": {"function": "w_tally", "signature": SIGNATURE, "returns": {"type": "unsigned"}},
        "sources": {"editable": [SOURCE_FILE, *(name for name, _ in more_sources)], "headers": [HEADER_FILE], "include_dirs": ["include"]},
        "compile": {"defines": [], "flags": list(flags)},
        "verification": {"harness": HARNESS_FILE, "checks": ["unsigned-overflow"], "unwind": 6, "timeout_s": 300},
        "gates": ["compile", "cbmc"],
    }
    return make_context(Spec.model_validate(data), root, tmp_path / "run")


def _run(argv: list[str], directory: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, cwd=directory, capture_output=True, text=True, timeout=TOOL_TIMEOUT_S, check=False)


def _clang_dump(directory: Path, text: str, flags: tuple[str, ...]) -> str | None:
    tools = toolchain()
    (directory / UNIT).write_text(text)
    (directory / OBJECT).unlink(missing_ok=True)
    compiled = _run([str(tools.clang), CLANG_STANDARD, *flags, *DEBUG_INFO_FLAGS, "-c", UNIT, "-o", OBJECT], directory)
    if compiled.returncode != 0 or not (directory / OBJECT).is_file():
        return None
    dumped = _run([str(tools.dwarfdump), *DEBUG_INFO_ARGS, OBJECT], directory)
    return dumped.stdout if dumped.returncode == 0 else None


def clang_dump(directory: Path, text: str, flags: tuple[str, ...] = ()) -> str:
    dump = _clang_dump(directory, text, flags)
    assert dump is not None, flags
    return dump


def clang_unit_records(directory: Path, text: str, flags: tuple[str, ...] = ()) -> ClangRecords:
    return clang_records(clang_dump(directory, text, flags))


def clang_records_unless_refused(directory: Path, text: str, flags: tuple[str, ...]) -> ClangRecords | None:
    dump = _clang_dump(directory, text, flags)
    if dump is None:
        return None
    try:
        return clang_records(dump)
    except DwarfDumpError:
        return None


def cbmc_unit_records(directory: Path, text: str, flags: tuple[str, ...] = (CBMC_STANDARD,)) -> RecordSet:
    (directory / UNIT).write_text(text)
    listed = _run([str(toolchain().cbmc), UNIT, *flags, *SHOW_SYMBOL_TABLE], directory)
    assert listed.returncode == 0, listed.stdout[-2000:]
    table = parse_symbol_table(listed.stdout)
    assert not isinstance(table, str), table
    return cbmc_records(table, str(directory))


def named(records: tuple[Record, ...], tag: str) -> Record:
    found = [record for record in records if record.tag == tag]
    assert len(found) == 1, (tag, [record.label for record in records])
    return found[0]


def layout_assertions(record: Record) -> list[str]:
    name = f"{record.kind.value} {record.tag}"
    assert record.problem is None and record.size_bits is not None, record
    lines = [f'_Static_assert(sizeof({name}) == {record.size_bits // BITS_PER_BYTE}, "size of {record.tag}");']
    for member in record.members:
        if member.named and not member.bit_field:
            assert member.bit_offset % BITS_PER_BYTE == 0, member
            lines.append(
                f"_Static_assert(__builtin_offsetof({name}, {member.dotted()}) == {member.bit_offset // BITS_PER_BYTE}, "
                f'"offset of {member.dotted()}");'
            )
        if member.named and not member.bit_field and member.bit_size:
            lines.append(
                f"_Static_assert(sizeof((({name} *)0)->{member.dotted()}) == {member.bit_size // BITS_PER_BYTE}, "
                f'"size of {member.dotted()}");'
            )
    return lines


def clang_accepts(directory: Path, text: str, flags: tuple[str, ...] = ()) -> subprocess.CompletedProcess[str]:
    (directory / UNIT).write_text(text)
    return _run([str(toolchain().clang), CLANG_STANDARD, *flags, "-fsyntax-only", UNIT], directory)


def cbmc_accepts(directory: Path, text: str, flags: tuple[str, ...] = (CBMC_STANDARD,)) -> subprocess.CompletedProcess[str]:
    (directory / UNIT).write_text(text)
    return _run([str(toolchain().cbmc), UNIT, *flags, *SHOW_SYMBOL_TABLE], directory)
