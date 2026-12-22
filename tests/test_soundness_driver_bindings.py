from __future__ import annotations

import re
from pathlib import Path

import pytest
from sanitizer_support import DRIVER, GOOD_SRC, make_project, make_spec

from leanc.backends.native_definitions import DriverSymbols, SymbolPlace
from leanc.backends.sanitizer import link_evidence, run_sanitizer_tests
from leanc.backends.sanitizer.link_evidence import OUTSIDE_EVERY_SECTION, driver_bindings, parse_link_map
from leanc.foundation.status import Outcome
from leanc.toolchain.context import VerifyOptions, make_context

OBJECT = "/run/build/drivers/00/driver.o"
RUNTIME = "/usr/lib/clang/libclang_rt.asan.a(asan.o)"
SCRIPT = "include/link.ld"
SCRIPT_FLAG = f"-T{SCRIPT}"
CASES = [{"name": "case", "args": ["10"]}]
ORACLE = "__attribute__((noinline)) int oracle(int n) { return n * 4 + 2; }\n"
FORWARD = "int candidate(int n) { return f(n); }\n"
ORACLE_DRIVER = DRIVER.replace("int main(", f"{ORACLE}{FORWARD}\nint main(").replace("r == 42", "r == oracle(n) && candidate(n) == r")
DECLARED_ONLY_DRIVER = ORACLE_DRIVER.replace(ORACLE, "int oracle(int n);\n")
JUMP_SCRIPT = "SECTIONS { .jump : { oracle = .; BYTE(0xe9) LONG(f - (. + 4)) } } INSERT AFTER .text;\n"
OWN_SECTION_SCRIPT = "SECTIONS { .note_f : { KEEP(*(.note_f)) } } INSERT AFTER .rodata;\n"
NOT_ITS_OWN = "does not use the driver's own definition of"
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
                [!provide]                        PROVIDE (own = moved)
                0x0000000000001000                moved = reached
                [0x0000000000001004]              grown = (grown + 0x4)
                *undef*                           odd = missing
                0x0000000000001190                in_runtime = taken
                0x0000000000001190                __bss_start = .
                0x0000000000001004                __in_editable = (reached + 0x4)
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

.jump           0x0000000000002000        0x5
                0x0000000000002000                jumps = .
                0x0000000000002000        0x1 BYTE 0xe9

.bss            0x0000000000003000       0x10 load address 0x0000000000003000
 COMMON         0x0000000000003000        0x4 {OBJECT}
                0x0000000000003000                shared
"""
PLAIN_LINK_MAP = re.sub(r"(?m)^ {16}\S+ +(?:moved|grown|in_runtime) = .*\n", "", LINK_MAP)
LONG_SECTION = ".text.a_section_name_on_its_own_line"


def _bindings(placed: dict[str, SymbolPlace], needed: tuple[str, ...] = (), text: str = PLAIN_LINK_MAP, roots: tuple[str, ...] = ("/run",)):
    link_map = parse_link_map(text, OBJECT, ["src/f.c"])
    assert link_map is not None
    return driver_bindings(link_map, DriverSymbols(frozenset(needed), frozenset(), placed=placed), roots)


@pytest.mark.parametrize("name, place", [("own", SymbolPlace(LONG_SECTION, 8)), ("shared", SymbolPlace("*COM*", 4))])
def test_a_definition_at_its_own_place_is_no_problem(name, place):
    assert _bindings({name: place}) == link_evidence.DriverBindings((), {})


@pytest.mark.parametrize(
    "name, place, where",
    [
        ("own", SymbolPlace(LONG_SECTION, 0), "other code or data of the driver"),
        ("own", SymbolPlace(".text", 8), "other code or data of the driver"),
        ("shared", SymbolPlace(".bss", 0), "other code or data of the driver"),
        ("reached", SymbolPlace(".text", 0), "src/f.c"),
        ("moved", SymbolPlace(LONG_SECTION, 8), "src/f.c"),
        ("grown", SymbolPlace(LONG_SECTION, 8), "src/f.c"),
        ("jumps", SymbolPlace(LONG_SECTION, 8), "bytes no input file provides"),
        ("odd", SymbolPlace(LONG_SECTION, 8), "bytes no input file provides"),
        ("absent", SymbolPlace(LONG_SECTION, 8), "a place the link map does not show"),
    ],
)
def test_a_definition_at_any_other_place_is_a_problem(name, place, where):
    found = _bindings({name: place}, text=LINK_MAP)
    assert found.replaced == {} and f"{NOT_ITS_OWN} '{name}' ({where})" in found.problems[0]


def test_a_name_the_runtime_or_the_linker_takes_is_listed():
    placed = {"taken": SymbolPlace(".text", 0), "_end": SymbolPlace(".data", 0)}
    found = _bindings(placed)
    assert found.problems == () and found.replaced == {"taken": "libclang_rt.asan.a(asan.o)", "_end": OUTSIDE_EVERY_SECTION}
    assert "'taken'" in _bindings(placed, roots=("/run", "/usr/lib")).problems[0]
    assert "'taken'" in _bindings(placed, text=PLAIN_LINK_MAP.replace(RUNTIME, "include/libf.a(f.o)")).problems[0]


def test_two_sections_at_one_address_are_a_problem():
    overlay = "\n.other          0x0000000000001100       0x40 load address 0x0000000000004000\n"
    assert _bindings({}, text=PLAIN_LINK_MAP + overlay.replace(".other", ".tbss ")).problems == ()
    found = _bindings({"own": SymbolPlace(LONG_SECTION, 8)}, text=PLAIN_LINK_MAP + overlay)
    assert found.problems == ("a linker script places two sections of the linked program at one address",)


def test_a_name_a_linker_input_binds_must_not_replace_project_code():
    assert _bindings({}, needed=("_end", "__bss_start", "reached", "printf")).problems == ()
    assert _bindings({}, text=LINK_MAP).problems[0].endswith("finds 'grown' (src/f.c), 'in_runtime' (libclang_rt.asan.a(asan.o)), 'moved' (src/f.c)")
    needed = {"jumps": "bytes no input file provides", "__in_editable": "src/f.c"}
    for name, place in needed.items():
        assert _bindings({}, needed=(name,)).problems[0].endswith(f"finds '{name}' ({place})")


@pytest.mark.parametrize(
    "text",
    [
        "",
        LINK_MAP.replace("Linker script and memory map", "Memory map"),
        LINK_MAP.replace(f"LOAD {OBJECT}\n", ""),
        LINK_MAP.replace(f"LOAD {OBJECT}\n", f"LOAD {OBJECT}\n" * 2),
        LINK_MAP.replace("LOAD /", "load /").replace(f"load {OBJECT}", f"LOAD {OBJECT}"),
        re.sub(r"(?m)^(\.\w+ +0x\w+)", r"\1:", LINK_MAP),
    ],
    ids=["empty", "header", "driver-absent", "driver-twice", "editable-absent", "output-sections"],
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
    "driver, flags, extra, name, where",
    [
        pytest.param(ORACLE_DRIVER, (SCRIPT_FLAG,), {SCRIPT: "SECTIONS { } INSERT AFTER .text;\noracle = f;\n"}, "oracle", "src/f.c", id="script"),
        pytest.param(ORACLE_DRIVER, ("-Linclude", "-loracle"), {"include/liboracle.so": "oracle = f;\n"}, "oracle", "src/f.c", id="text-library"),
        pytest.param(ORACLE_DRIVER, (SCRIPT_FLAG,), {SCRIPT: "SECTIONS { } INSERT AFTER .text;\noracle = candidate;\n"}, "oracle", "other code or data of the driver", id="forward"),
        pytest.param(ORACLE_DRIVER, (SCRIPT_FLAG, "-ffunction-sections", "-s"), {SCRIPT: "SECTIONS { } INSERT AFTER .text;\noracle = candidate;\n"}, "oracle", "other code or data of the driver", id="forward-own-sections"),
        pytest.param(ORACLE_DRIVER, (SCRIPT_FLAG,), {SCRIPT: JUMP_SCRIPT}, "oracle", "bytes no input file provides", id="jump"),
        pytest.param(DECLARED_ONLY_DRIVER, (SCRIPT_FLAG,), {SCRIPT: "SECTIONS { } INSERT AFTER .text;\noracle = f;\n"}, "oracle", "src/f.c", id="declared-only"),
        pytest.param(DECLARED_ONLY_DRIVER, (SCRIPT_FLAG,), {SCRIPT: JUMP_SCRIPT}, "oracle", "bytes no input file provides", id="declared-only-jump"),
        pytest.param(ORACLE_DRIVER, (SCRIPT_FLAG,), {SCRIPT: "SECTIONS { } INSERT AFTER .text;\nf = oracle;\n"}, "f", "other code or data of the driver", id="target"),
        pytest.param(DRIVER.replace("int main(", "__attribute__((weak)) int g(int n) { return n; }\nint main("), (), {}, "g", "src/f.c", id="weak"),
        pytest.param(DRIVER.replace("int main(", "int counter;\nint main(").replace("return r", "if (counter) return 0;\n    return r"), ("-fcommon",), {}, "counter", "src/f.c", id="common"),
    ],
)
def test_a_driver_bound_to_other_code_never_passes(needs_clang, needs_bwrap, tmp_path, driver, flags, extra, name, where):
    source = GOOD_SRC + "int g(int n);\nint g(int n) { return n; }\nint counter = 0;\n"
    result = _tested(tmp_path, driver, flags, extra, source)
    assert result.outcome is Outcome.ERROR and f"'{name}' ({where}" in result.summary, result.summary
    assert result.failures == []


def test_a_failing_test_wins_over_a_driver_bound_to_other_code(needs_clang, needs_bwrap, tmp_path):
    script = {SCRIPT: "SECTIONS { } INSERT AFTER .text;\noracle = f;\n"}
    result = _tested(tmp_path, ORACLE_DRIVER, (SCRIPT_FLAG,), script, GOOD_SRC.replace("n + 32", "*(volatile int *)0"))
    assert result.outcome is Outcome.FAIL and NOT_ITS_OWN not in result.summary, result.summary
    assert result.details["driver_bindings"]["definitions"] > 0


@pytest.mark.parametrize(
    "flags",
    [
        (),
        ("-s",),
        ("-fcommon",),
        ("-ffunction-sections", "-fdata-sections"),
        ("-fuse-ld=lld",),
        ("-fuse-ld=gold", "-Werror"),
        ("-no-pie", "-gsplit-dwarf"),
        (SCRIPT_FLAG, "-Werror"),
    ],
    ids=lambda flags: " ".join(flags) or "none",
)
def test_a_driver_that_keeps_its_definitions_passes(needs_clang, needs_bwrap, tmp_path, flags):
    driver = ORACLE_DRIVER.replace("int main(", f"{EVERY_KIND_OF_DEFINITION}\nint main(")
    result = _tested(tmp_path, driver, flags, {SCRIPT: OWN_SECTION_SCRIPT})
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["driver_bindings"]["replaced"] == {} and result.details["driver_bindings"]["definitions"] > 12
    assert result.details["build"]["warnings"] == 0


def test_a_name_the_sanitizer_runtime_or_the_linker_takes_is_shown(needs_clang, needs_bwrap, tmp_path):
    taken = "__attribute__((weak)) int xdr_int(void *x, int *p) { return x == p; }\nint _end = 5;\nint main("
    result = _tested(tmp_path, DRIVER.replace("int main(", taken))
    assert result.outcome is Outcome.PASS, result.summary
    replaced = result.details["driver_bindings"]["replaced"]
    assert set(replaced) == {"xdr_int", "_end"} and "libclang_rt" in replaced["xdr_int"]
    assert replaced["_end"] == OUTSIDE_EVERY_SECTION


def test_a_map_of_another_linker_is_an_error(needs_clang, needs_bwrap, tmp_path, monkeypatch):
    monkeypatch.setattr(link_evidence, "MEMORY_MAP_HEADER", "\nMemory map of another linker\n")
    result = _tested(tmp_path, DRIVER)
    assert result.outcome is Outcome.ERROR and "wrote no link map Lean C can read" in result.summary, result.summary
