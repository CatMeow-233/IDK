from __future__ import annotations

import subprocess

import pytest
from clang_driver_support import cc1_changes, minimal_source, option_spellings

from leanc.backends.cbmc.text_agreement import COMPARED_CODE_FLAGS, ComparedUnit, preprocessed_input_argv
from leanc.specs.compile_options import flag_rejection, has_no_semantic_effect
from leanc.specs.unapplied_flags import FlagEffect, flag_effect, flags_with_effect, may_optimise
from leanc.toolchain.tools import find_tool

SCANNED_PREFIXES = ("-O", "-f", "-m", "-W")
SPELLINGS_THE_DRIVER_TAKES_IN_TWO_COMPILES = frozenset({"-save-temps", "-fembed-bitcode"})
JOINED_SPELLINGS = (
    "-O0", "-O1", "-O2", "-O3", "-Os", "-Oz", "-Og", "-ffp-contract=on", "-ffp-contract=off", "-ffp-model=precise",
    "-ffp-model=strict", "-ftrivial-auto-var-init=zero", "-fno-builtin-memcpy", "-fvisibility=hidden", "-mcmodel=small",
    "-fzero-call-used-regs=used-gpr", "-mprefer-vector-width=256", "-fuse-ld=lld", "-falign-functions=16", "-falign-loops=16",
    "-lm", "-pthread", "-static", "-pie", "-no-pie", "-rdynamic", "-pipe", "-Qn", "-mtune=x86-64-v3", "-march=x86-64-v3",
    "-mlong-double-64", "-fpack-struct=1", "-fexcess-precision=fast", "-ffp-eval-method=double", "-fstrict-flex-arrays=3",
    "-fmacro-prefix-map=a=b", "-mfpmath=sse", "-integrated-as",
    "-no-integrated-as", "-ftls-model=initial-exec", "-mstack-alignment=16", "-shared",
)
OPTIMISER_AND_CODE_SHAPE = frozenset({
    "-O0", "-O1", "-O2", "-O3", "-Og", "-Os", "-Oz", "-disable-red-zone", "-fcf-protection=full", "-fdata-sections",
    "-ffunction-sections", "-fexceptions", "-fhalf-no-semantic-interposition", "-finline-functions", "-finline-hint-functions",
    "-fno-inline", "-fno-inline-functions", "-fno-jump-tables", "-fno-optimize-sibling-calls", "-fno-plt", "-fno-unroll-loops",
    "-funroll-loops", "-fstack-clash-protection", "-stack-protector", "-fvisibility=hidden", "-mcmodel=small",
    "-mframe-pointer=non-leaf", "-mframe-pointer=none", "-mframe-pointer=all", "-mstackrealign", "-vectorize-loops",
    "-vectorize-slp", "-mrelax-all", "-pic-is-pie", "-pic-level", "pic", "static", "-static-define", "-pthread",
    "-funwind-tables=2", "-D__GCC_HAVE_DWARF2_CFI_ASM=1", "-function-alignment", "-falign-loops=16", "1", "2", "3", "4",
    "-fzero-call-used-regs=used-gpr", "-mprefer-vector-width=256", "generic", "x86-64-v3", "-flto=full", "-flto=thin", "-flto-unit",
    "-emit-llvm-bc", "-emit-obj", "-ffat-lto-objects", "-ftls-model=initial-exec", "-mstack-alignment=16", "-target-feature",
    "+vzeroupper", "-vzeroupper",
})
TOOL_OUTPUT = frozenset({
    "-Qn", "-Wdeprecated", "-Wno-deprecated", "-mllvm", "-generate-type-units", "-stack-usage-file", "probe.su", "-S", "-no-integrated-as",
    "-faddrsig", "-fno-dwarf-directory-asm", "probe.o", "-record-command-line",
})
TOOL_OUTPUT_PARTS = ("diagnostics", "debug")
NAMED_LIKE_THEIR_DEFINITION = frozenset({"-fno-builtin", "-fno-builtin-memcpy", "-fsigned-wchar", "-fwchar-type=int"})
X86_64_DEFAULT = frozenset({"-mfpmath", "sse"})
UNDEFINED_BEHAVIOUR_DEFINED = frozenset({
    "-fwrapv", "-ftrapv", "-relaxed-aliasing", "-fno-delete-null-pointer-checks", "-ftrivial-auto-var-init=zero",
})
STRICTER_FLOATING_POINT = frozenset({
    "-ffp-contract=off", "-ffp-contract=on", "-ffp-exception-behavior=strict", "-frounding-math", "-fno-rounding-math",
})
KEEPS_THE_CHECKED_SEMANTICS = (
    OPTIMISER_AND_CODE_SHAPE | TOOL_OUTPUT | NAMED_LIKE_THEIR_DEFINITION | X86_64_DEFAULT | UNDEFINED_BEHAVIOUR_DEFINED
    | STRICTER_FLOATING_POINT
)
SEEN_IN_FRONT_END_OUTPUT = frozenset({
    "-target-cpu", "-tune-cpu", "-target-feature", "generic", "x86-64", "x86-64-v3", "-ffreestanding", "-fshort-enums",
    "-fpack-struct=1", "-malign-double", "-mlong-double-64", "-mlong-double-80", "-mlong-double-128", "-mms-bitfields",
    "-fms-extensions", "-fblocks", "-fgnu89-inline", "-fmath-errno", "-ffp-exception-behavior=ignore",
    "-ffloat16-excess-precision=fast", "-fbfloat16-excess-precision=fast", "-ffp-eval-method=double",
    "-fstrict-flex-arrays=3", "-fmacro-prefix-map=a=b", "-funwind-tables=2", "-D__GCC_HAVE_DWARF2_CFI_ASM=1",
})
NO_X86_64_CPU = "-mtune=x86-64-v3"
ONE_PROGRAM_IN_TWO_LAYOUTS = ("int f(int *p) { return p[1] << 1; }\n", "int f(int *p)\n{\n    return (p[1] << 1);\n}\n")
TARGET_FEATURE_SIGNS = ("+", "-")
TARGET_FEATURE_OPTIONS = ("-m", "-mno-")
UNKNOWN = (
    "-Ofast", "-O4", "-ffast-math", "-ffinite-math-only", "-funsafe-math-optimizations", "-fassociative-math",
    "-freciprocal-math", "-fno-signed-zeros", "-ffp-contract=fast", "-ffp-model=fast", "-fdenormal-fp-math=positive-zero",
    "-mrecip=all", "-mfpmath=387", "-fmerge-all-constants", "-fcommon", "-fshort-wchar", "-fms-compatibility", "-m32", "-mx32",
    "-mno-sse2", "-msoft-float", "-Tinclude/crc.ld", "-Linclude", "-std=c2y", "-finstrument-functions", "-fhosted",
    "-fsuch-flag-leanc-does-not-know", "-O2x", "-lm -ffast-math", "-fPICx", "-fuse-ld=other",
)
JUDGED_BY_FRONT_END_OUTPUT = (
    "-march=native", "-mavx2", "-mfma", "-mno-fma", "-msse4.2", "-ffreestanding", "-fshort-enums", "-mlong-double-64",
    "-malign-double", "-fpack-struct=1", "-mms-bitfields", "-fno-math-errno", "-UPREDEFINED", "-isystemthird_party",
    "-ffp-eval-method=double", "-fstrict-flex-arrays=3", "-fmacro-prefix-map=/build=.",
)
HARDENING_WITHOUT_ANOTHER_PROGRAM = (
    "-fzero-call-used-regs=used", "-fzero-call-used-regs=all-gpr-arg", "-mprefer-vector-width=256", "-fuse-ld=lld",
    "-fstack-protector-strong", "-fstack-clash-protection", "-fcf-protection=full", "-ftrivial-auto-var-init=zero", "-fPIE",
)


def _spellings(effect: FlagEffect) -> list[str]:
    listed = [spelling for prefix in SCANNED_PREFIXES for spelling in option_spellings(prefix)]
    checked = [s for s in dict.fromkeys([*listed, *JOINED_SPELLINGS]) if not has_no_semantic_effect(s) and flag_rejection([s]) is None]
    return [s for s in checked if flag_effect(s) is effect and s not in SPELLINGS_THE_DRIVER_TAKES_IN_TWO_COMPILES]


def _front_end_changes(source, spelling: str) -> set[str]:
    added, removed = cc1_changes(source, [spelling])
    return {option for option in [*added, *removed] if "/" not in option}


def _names_the_target_feature(option: str, spelling: str) -> bool:
    return option[:1] in TARGET_FEATURE_SIGNS and spelling in {prefix + option[1:] for prefix in TARGET_FEATURE_OPTIONS}


def test_every_option_accepted_without_a_program_comparison_keeps_the_checked_semantics(needs_clang, tmp_path):
    source = minimal_source(tmp_path, ".c")
    spellings = _spellings(FlagEffect.MACROS_ONLY)
    assert len(spellings) > len(JOINED_SPELLINGS)
    unexpected = {}
    for spelling in spellings:
        changed = {o for o in _front_end_changes(source, spelling) if not any(part in o for part in TOOL_OUTPUT_PARTS)}
        if changed - KEEPS_THE_CHECKED_SEMANTICS:
            unexpected[spelling] = sorted(changed - KEEPS_THE_CHECKED_SEMANTICS)
    assert unexpected == {}


def test_every_measured_option_only_changes_what_the_front_end_output_shows(needs_clang, tmp_path):
    source = minimal_source(tmp_path, ".c")
    unexpected = {}
    for spelling in _spellings(FlagEffect.FRONT_END_OUTPUT):
        changed = {o for o in _front_end_changes(source, spelling) if not _names_the_target_feature(o, spelling)}
        if changed - SEEN_IN_FRONT_END_OUTPUT:
            unexpected[spelling] = sorted(changed - SEEN_IN_FRONT_END_OUTPUT)
    assert unexpected == {}


def test_no_accepted_option_makes_the_compared_code_depend_on_the_layout_of_the_text(needs_clang, tmp_path):
    accepted = [*_spellings(FlagEffect.MACROS_ONLY), *_spellings(FlagEffect.FRONT_END_OUTPUT), "-fembed-bitcode", "-fembed-bitcode=marker"]
    options = [spelling for spelling in accepted if spelling != NO_X86_64_CPU]
    text = tmp_path / "unit.i"
    unit = ComparedUnit("unit.c", [find_tool("clang"), *options, "-E", "unit.c"], "", tmp_path, text)
    code = []
    for layout in ONE_PROGRAM_IN_TWO_LAYOUTS:
        text.write_text(layout, encoding="utf-8")
        argv = preprocessed_input_argv(unit.view_argv, COMPARED_CODE_FLAGS, str(text))
        code.append(subprocess.run(argv, capture_output=True, text=True, timeout=120, check=True, cwd=tmp_path).stdout)
    assert "define" in code[0] and code[0] == code[1]


@pytest.mark.parametrize("flag", UNKNOWN)
def test_an_option_not_known_to_keep_the_program_is_unknown(flag):
    assert flag_effect(flag) is FlagEffect.UNKNOWN


@pytest.mark.parametrize("flag", JUDGED_BY_FRONT_END_OUTPUT)
def test_an_option_whose_effect_the_front_end_output_shows_is_measured(flag):
    assert flag_effect(flag) is FlagEffect.FRONT_END_OUTPUT


@pytest.mark.parametrize("flag", HARDENING_WITHOUT_ANOTHER_PROGRAM)
def test_hardening_options_change_macros_at_most(flag):
    assert flag_effect(flag) is FlagEffect.MACROS_ONLY


def test_flags_are_selected_in_their_order():
    flags = ("-O2", "-mavx2", "-ffast-math", "-lm", "-UX", "-Ofast")
    assert flags_with_effect(flags, FlagEffect.MACROS_ONLY) == ("-O2", "-lm")
    assert flags_with_effect(flags, FlagEffect.FRONT_END_OUTPUT) == ("-mavx2", "-UX")
    assert flags_with_effect(flags, FlagEffect.UNKNOWN) == ("-ffast-math", "-Ofast")


@pytest.mark.parametrize("flags, optimised", [(("-O0", "-fPIC"), False), (("-O",), True), (("-Og",), True), (("-lO2",), False)])
def test_only_an_optimisation_level_may_optimise(flags, optimised):
    assert may_optimise(flags) is optimised
