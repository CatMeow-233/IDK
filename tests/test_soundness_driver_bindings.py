from __future__ import annotations

from pathlib import Path

import pytest
from sanitizer_support import DRIVER, GOOD_SRC, make_project, make_spec

from leanc.backends.native_definitions import DriverSymbols, SymbolPlace
from leanc.backends.sanitizer import link_evidence, run_sanitizer_tests
from leanc.backends.approved_view import APPROVED_FILE_PROBLEMS
from leanc.backends.sanitizer.driver_program import DRIVER_BINDINGS_RULE_ID
from leanc.backends.sanitizer.link_evidence import CHOSEN_BY_THE_LINKER, driver_bindings, linker_script, parse_link_map
from leanc.foundation.status import Outcome
from leanc.toolchain.context import VerifyOptions, make_context

OBJECT = "/run/build/drivers/00/driver.o"
RUNTIME = "/usr/lib/clang/libclang_rt.asan.a(asan.o)"
SCRIPT = "include/link.ld"
SCRIPT_FLAG = f"-T{SCRIPT}"
CASES = [{"name": "case", "args": ["10"]}]
ORACLE = "__attribute__((noinline)) int oracle(int n) { return n * 4 + 2; }\n"
ORACLE_DRIVER = DRIVER.replace("int main(", f"{ORACLE}\nint main(").replace("r == 42", "r == oracle(n)")
EXPECTED_DRIVER = DRIVER.replace("int main(", '__attribute__((section("expected"))) int want = 42;\n\nint main(').replace("== 42", "== want")
WANTS_ZERO_SCRIPT = "SECTIONS { .expected (NOLOAD) : { *(expected) } } INSERT AFTER .bss;\n"
OWN_SECTION_SCRIPT = "SECTIONS { .note_f : { KEEP(*(.note_f)) } } INSERT AFTER .rodata;\n"
NOT_ITS_OWN = "does not use tests/driver.c's own definition of"
SCRIPT_REFUSED = "changes the linker script"
EVERY_KIND_OF_DEFINITION = """
int zeroed = 0;
int tentative;
int set = 7;
const int table[3] = {1, 2, 3};
_Thread_local int thread_zeroed;
_Thread_local int thread_set = 4;
__attribute__((visibility("hidden"))) int hidden_value = 5;
__attribute__((weak)) int weak_value = 6;
__attribute__((section("own_data"))) int placed = 8;
__asm__(".globl version_abs\\n.set version_abs, 5\\n");
int renamed(int n) __attribute__((alias("oracle")));
"""
LINK_MAP = f"""
Discarded input sections

 .text          0x0000000000000000       0x10 {OBJECT}

Linker script and memory map

LOAD /usr/lib/crt1.o
LOAD /usr/lib/clang/libclang_rt.asan.a
LOAD /tmp/f-1.o
LOAD {OBJECT}
                [!provide]                        PROVIDE (own = .)
                0x0000000000000350                . = SIZEOF_HEADERS
                0x0000000000001200                PROVIDE (__etext = .)
                0x0000000000009000                _end = .

.text           0x0000000000001000      0x200
 *(.text)
 .text          0x0000000000001000       0x20 /tmp/f-1.o
                0x0000000000001000                reached
 *fill*         0x0000000000001020       0x10
 .text.a_section_name_on_its_own_line
                0x0000000000001100       0x40 {OBJECT}
                0x0000000000001108                own
                0x0000000000001110                shifted
 .text          0x0000000000001180       0x40 {RUNTIME}
                0x0000000000001190                taken

.bss            0x0000000000003000       0x10 load address 0x0000000000003000
 COMMON         0x0000000000003000        0x4 {OBJECT}
                0x0000000000003000                shared
"""
LONG_SECTION = ".text.a_section_name_on_its_own_line"


def _bindings(placed: dict[str, SymbolPlace], text: str = LINK_MAP, roots: tuple[str, ...] = ("/run",)):
    link_map = parse_link_map(text, OBJECT, ["src/f.c"])
    assert link_map is not None
    return driver_bindings(link_map, DriverSymbols(frozenset(), frozenset(), placed=placed), roots)


@pytest.mark.parametrize(
    "name, place",
    [("own", SymbolPlace(LONG_SECTION, 8)), ("shared", SymbolPlace("*COM*", 4)), ("version_abs", SymbolPlace("*ABS*", 5))],
)
def test_a_definition_at_its_own_place_is_no_problem(name, place):
    assert _bindings({name: place}) == link_evidence.DriverBindings(None, {})


@pytest.mark.parametrize(
    "name, place, where",
    [
        ("own", SymbolPlace(LONG_SECTION, 0), "other code or data of the driver"),
        ("own", SymbolPlace(".text", 8), "other code or data of the driver"),
        ("reached", SymbolPlace(".text", 0), "src/f.c"),
        ("reached", SymbolPlace("*COM*", 4), "src/f.c"),
        ("reached", SymbolPlace("*ABS*", 0), "src/f.c"),
        ("absent", SymbolPlace(LONG_SECTION, 8), "a place the link map does not show"),
    ],
)
def test_a_definition_at_any_other_place_is_refused(name, place, where):
    assert _bindings({name: place}) == link_evidence.DriverBindings(f"'{name}' ({where})", {})


def test_a_name_the_runtime_or_the_linker_takes_is_listed():
    placed = {"taken": SymbolPlace(".text", 0), "_end": SymbolPlace("*ABS*", 0), "__etext": SymbolPlace(".data", 0)}
    found = _bindings(placed)
    chosen = {"_end": CHOSEN_BY_THE_LINKER, "__etext": CHOSEN_BY_THE_LINKER}
    assert found == link_evidence.DriverBindings(None, {**chosen, "taken": "libclang_rt.asan.a(asan.o)"})
    assert "'taken'" in _bindings(placed, roots=("/run", "/usr/lib")).refused
    assert "'taken'" in _bindings(placed, text=LINK_MAP.replace(RUNTIME, "include/libf.a(f.o)")).refused


@pytest.mark.parametrize(
    "content, is_script",
    [
        (b"\x7fELF\x02\x01\x01", False),
        (b"!<arch>\n", False),
        (b"/* GNU ld script */\nOUTPUT_FORMAT(elf64-x86-64)\nGROUP ( /lib/libc.so.6 -lgcc AS_NEEDED ( /lib64/ld-linux-x86-64.so.2 ) )\n", False),
        (b"oracle = f;\n", True),
        (b"INPUT(-lm) ENTRY(done)\n", True),
        (b"INPUT(-lm)\nINCLUDE more.ld\n", True),
        (b"/* GROUP(-lm) */ SECTIONS { .expected (NOLOAD) : { *(expected) } } INSERT AFTER .bss;\n", True),
        (None, True),
    ],
    ids=["object", "archive", "system-library", "assignment", "entry", "include", "sections", "missing"],
)
def test_a_loaded_text_file_that_does_more_than_name_libraries_is_a_script(tmp_path, content, is_script):
    if content is not None:
        (tmp_path / "liboracle.so").write_bytes(content)
    link_map = parse_link_map(LINK_MAP.replace("LOAD /usr/lib/crt1.o\nLOAD /usr/lib/clang/libclang_rt.asan.a\n", "LOAD liboracle.so\n"), OBJECT, ["src/f.c"])
    assert link_map is not None
    assert linker_script([], link_map, tmp_path) == ("liboracle.so" if is_script else None)
    assert linker_script(["-Wall", "-Tdata=0x10000"], link_map, tmp_path) == "-Tdata=0x10000"


@pytest.mark.parametrize(
    "text",
    [
        "",
        LINK_MAP.replace("Linker script and memory map", "Memory map"),
        LINK_MAP.replace(f"LOAD {OBJECT}\n", ""),
        LINK_MAP.replace(f"LOAD {OBJECT}\n", f"LOAD {OBJECT}\n" * 2),
        LINK_MAP.replace("LOAD /", "load /").replace(f"load {OBJECT}", f"LOAD {OBJECT}"),
    ],
    ids=["empty", "header", "driver-absent", "driver-twice", "editable-absent"],
)
def test_a_link_map_that_does_not_name_every_object_is_not_read(text):
    assert parse_link_map(text, OBJECT, ["src/f.c"]) is None


def _context(tmp_path: Path, driver: str, flags: tuple[str, ...] = (), extra: dict[str, str] | None = None, source: str = GOOD_SRC):
    root = make_project(tmp_path / "project", source, driver)
    spec = make_spec(CASES)
    spec.compile.flags = list(flags)
    for rel, text in (extra or {}).items():
        (root / rel).write_text(text)
        spec.sources.headers.append(rel)
    return make_context(spec, root, tmp_path / "run", VerifyOptions(allow_unsandboxed=True))


def _tested(*arguments, **options):
    return run_sanitizer_tests(_context(*arguments, **options))


@pytest.mark.parametrize(
    "driver, flags, extra",
    [
        pytest.param(ORACLE_DRIVER, (SCRIPT_FLAG,), {SCRIPT: "SECTIONS { } INSERT AFTER .text;\noracle = f;\n"}, id="binds-the-oracle"),
        pytest.param(EXPECTED_DRIVER, (SCRIPT_FLAG,), {SCRIPT: WANTS_ZERO_SCRIPT}, id="blanks-the-expected-value"),
        pytest.param(ORACLE_DRIVER, ("-Linclude", "-loracle"), {"include/liboracle.so": "oracle = f;\n"}, id="text-library"),
        pytest.param(DRIVER, (SCRIPT_FLAG,), {SCRIPT: OWN_SECTION_SCRIPT}, id="places-a-section"),
    ],
)
def test_a_program_linked_with_a_linker_script_never_passes(needs_clang, needs_bwrap, tmp_path, driver, flags, extra):
    source = GOOD_SRC.replace("n + 32", "0 * n") if driver is EXPECTED_DRIVER else GOOD_SRC
    result = _tested(tmp_path, driver, flags, extra, source)
    assert result.outcome is Outcome.ERROR and SCRIPT_REFUSED in result.summary, result.summary
    assert result.failures == []


@pytest.mark.parametrize(
    "driver, flags, name",
    [
        pytest.param(DRIVER.replace("int main(", "__attribute__((weak)) int g(int n) { return n; }\nint main("), (), "g", id="weak"),
        pytest.param(DRIVER.replace("int main(", "int counter;\nint main(").replace("return r", "if (counter) return 0;\n    return r"), ("-fcommon",), "counter", id="common"),
    ],
)
def test_a_driver_definition_the_editable_code_replaces_never_passes(needs_clang, needs_bwrap, tmp_path, driver, flags, name):
    source = GOOD_SRC + "int g(int n);\nint g(int n) { return n; }\nint counter = 0;\n"
    result = _tested(tmp_path, driver, flags, source=source)
    assert result.outcome is Outcome.ERROR and f"{NOT_ITS_OWN} '{name}' (src/f.c)" in result.summary, result.summary
    assert result.failures == []


def test_a_failing_test_wins_over_a_linker_script(needs_clang, needs_bwrap, tmp_path):
    result = _tested(tmp_path, DRIVER, (SCRIPT_FLAG,), {SCRIPT: OWN_SECTION_SCRIPT}, GOOD_SRC.replace("n + 32", "*(volatile int *)0"))
    assert result.outcome is Outcome.FAIL and SCRIPT_REFUSED not in result.summary, result.summary
    (found,) = [item for item in result.diagnostics if item.rule_id == DRIVER_BINDINGS_RULE_ID]
    assert SCRIPT_REFUSED in found.message and found.location.file == "tests/driver.c"
    assert result.details[APPROVED_FILE_PROBLEMS] == [found.message]


def test_a_linker_that_clang_does_not_find_stays_a_build_failure(needs_clang, needs_bwrap, tmp_path):
    result = _tested(tmp_path, DRIVER, ("-fuse-ld=absent",))
    assert result.outcome is Outcome.FAIL and "sanitizer build failed" in result.summary, result.summary
    assert "-fuse-ld=absent" in result.summary


@pytest.mark.parametrize(
    "flags",
    [
        (),
        ("-s",),
        ("-fcommon",),
        ("-ffunction-sections", "-fdata-sections"),
        ("-fuse-ld=bfd", "-Werror"),
        ("-no-pie", "-gsplit-dwarf"),
        ("-Linclude", "-lnames", "-Werror"),
    ],
    ids=lambda flags: " ".join(flags) or "none",
)
def test_a_driver_that_keeps_its_definitions_passes(needs_clang, needs_bwrap, tmp_path, flags):
    driver = ORACLE_DRIVER.replace("int main(", f"{EVERY_KIND_OF_DEFINITION}\nint main(")
    result = _tested(tmp_path, driver, flags, {"include/libnames.so": "/* names a library */ INPUT(-lm)\n"})
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["driver_bindings"]["replaced"] == {} and result.details["driver_bindings"]["definitions"] > 12
    assert result.details["build"]["warnings"] == 0


def test_a_name_the_sanitizer_runtime_or_the_linker_takes_is_shown(needs_clang, needs_bwrap, tmp_path):
    taken = "__attribute__((weak)) int xdr_int(void *x, int *p) { return x == p; }\nint _end = 5;\nint main("
    result = _tested(tmp_path, DRIVER.replace("int main(", taken))
    assert result.outcome is Outcome.PASS, result.summary
    replaced = result.details["driver_bindings"]["replaced"]
    assert set(replaced) == {"xdr_int", "_end"} and "libclang_rt" in replaced["xdr_int"]
    assert replaced["_end"] == CHOSEN_BY_THE_LINKER


def test_a_map_of_another_linker_is_an_error(needs_clang, needs_bwrap, tmp_path, monkeypatch):
    monkeypatch.setattr(link_evidence, "MEMORY_MAP_HEADER", "\nMemory map of another linker\n")
    result = _tested(tmp_path, DRIVER)
    assert result.outcome is Outcome.ERROR and "wrote no link map Lean C can read" in result.summary, result.summary
