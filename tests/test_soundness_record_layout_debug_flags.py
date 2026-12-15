from __future__ import annotations

from pathlib import Path

from clang_driver_support import option_spellings
from record_layout_support import clang_records_unless_refused, clang_unit_records

from leanc.backends.cbmc.record_layouts import DEBUG_INFO_FLAGS, PATH_REWRITING_PREFIXES, debug_info_rewriting_flags
from leanc.backends.dwarf_records import ClangRecords

DEBUG_OPTION_PREFIXES = (
    "-g",
    "-fdebug",
    "-fno-debug",
    "-ffile",
    "-fmacro-prefix",
    "-fcoverage",
    "-fprofile-prefix",
    "-fstandalone",
    "-fno-standalone",
    "-feliminate",
    "-fno-eliminate",
    "-flimit-debug",
    "-fno-limit-debug",
    "-fsplit-dwarf",
    "-fno-split-dwarf",
    "-fdwarf",
    "-fno-dwarf",
    "-fforce-dwarf",
    "-fno-force-dwarf",
    "-femit-dwarf",
    "-fuse-ctor-homing",
    "-fmodules-debuginfo",
    "-fno-modules-debuginfo",
    "-fpch-debuginfo",
    "-fno-pch-debuginfo",
    "-fjmc",
    "-fno-jmc",
)
JOINED_VALUE_SUFFIX = "="
PLAIN_VALUES = ("4", "zlib", "single", "/usr/include")
MIN_SCANNED_SPELLINGS = 90
SPELLINGS_THAT_MUST_BE_SCANNED = frozenset(
    {
        "-g0",
        "-g1",
        "-gline-tables-only",
        "-gsplit-dwarf",
        "-gdwarf-4",
        "-gdwarf64",
        "-gz",
        "-gmodules",
        "-gcodeview",
        "-gembed-source",
        "-fdebug-types-section",
        "-fno-standalone-debug",
        "-feliminate-unused-debug-types",
        "-fdebug-prefix-map=",
        "-ffile-prefix-map=",
        "-fmacro-prefix-map=",
        "-fcoverage-prefix-map=",
        "-fdebug-compilation-dir=",
        "-ffile-compilation-dir=",
        "-fcoverage-compilation-dir=",
    }
)
SAMPLE = (
    "struct plain { char c; int i; };\n"
    "typedef struct { int a; char b; } unnamed_t;\n"
    "typedef unsigned char cell_t[16];\n"
    "enum color { RED, GREEN };\n"
    "union overlay { int i; char c[6]; };\n"
    "struct uses { struct plain p; unnamed_t u; cell_t cells; enum color k; union overlay o; };\n"
    "struct unused { long l; };\n"
    "struct uses anchor;\n"
    "int main(void) { struct local { short s; } v = {1}; return v.s + (int)sizeof(anchor); }\n"
)


def _spellings() -> list[str]:
    return sorted({spelling for prefix in DEBUG_OPTION_PREFIXES for spelling in option_spellings(prefix)})


def _entries(spelling: str, directory: Path) -> list[str]:
    if not spelling.endswith(JOINED_VALUE_SUFFIX):
        return [spelling]
    return [spelling + value for value in (f"{directory}=/usr/include", str(directory), *PLAIN_VALUES)]


def _read(records: ClangRecords) -> tuple:
    return (records.records, records.typedefs, records.tags, records.objects, records.comp_dir, records.unit_name)


def test_every_debug_information_option_is_refused_or_leaves_the_records_as_they_are(tmp_path, needs_dwarfdump):
    baseline = clang_unit_records(tmp_path, SAMPLE)
    assert len(baseline.records) == 6 and set(baseline.typedefs) == {"unnamed_t"} and "cell_t" in baseline.objects
    spellings = _spellings()
    assert len(spellings) >= MIN_SCANNED_SPELLINGS and SPELLINGS_THAT_MUST_BE_SCANNED <= set(spellings)
    changed = []
    kept = 0
    for spelling in spellings:
        for entry in _entries(spelling, tmp_path):
            if debug_info_rewriting_flags([entry]):
                continue
            records = clang_records_unless_refused(tmp_path, SAMPLE, (entry,))
            if records is None:
                continue
            kept += 1
            if _read(records) != _read(baseline):
                changed.append(entry)
    assert changed == []
    assert kept >= MIN_SCANNED_SPELLINGS


def test_the_refused_debug_information_options_are_the_ones_that_change_what_is_read(tmp_path, needs_dwarfdump):
    baseline = clang_unit_records(tmp_path, SAMPLE)
    renamed = clang_unit_records(tmp_path, SAMPLE, ("-gcodeview",))
    assert set(renamed.tags) - set(baseline.tags) == {"struct unnamed_t"}
    for prefix in PATH_REWRITING_PREFIXES:
        moved = clang_unit_records(tmp_path, SAMPLE, (f"{prefix}=/usr/include",)) if "dir" in prefix else None
        mapped = clang_unit_records(tmp_path, SAMPLE, (f"{prefix}={tmp_path}=/usr/include",)) if moved is None else moved
        assert _read(mapped) != _read(baseline), prefix


def test_the_debug_information_options_of_the_step_are_not_refused_themselves():
    assert debug_info_rewriting_flags(list(DEBUG_INFO_FLAGS)) == []
