from __future__ import annotations

import dataclasses
import stat
from dataclasses import dataclass

import pytest
from cbmc_support import rewrite_protected
from record_layout_support import (
    layout_project,
    without_the_text_comparison,
    without_the_unapplied_flag_step,
    without_the_word_rule,
)

from leanc.backends.cbmc import gate as cbmc_gate
from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.argv import compile_translation
from leanc.backends.cbmc.compile_flags import normalize_host_architecture
from leanc.backends.cbmc.execution import cbmc_limits
from leanc.backends.cbmc.findings import UNAPPLIED_FLAGS
from leanc.backends.cbmc.flag_effects import FRONT_END_ARGS, static_flag_refusal, unapplied_flags_problem
from leanc.backends.cbmc.program_inputs import ProgramInputs, prepare_inputs
from leanc.backends.cbmc.text_agreement import Agreement
from leanc.foundation.status import Outcome

HARNESS_HEAD = (
    '#include <assert.h>\n#include <stddef.h>\n#include "leanc.h"\n#include "w.h"\n'
    "float nondet_float(void);\nunsigned short nondet_ushort(void);\nint main(void)\n{\n"
)
NESTED_HEADER = "include/lanes.h"
HARNESS_TAIL = '    LEANC_REACH("called");\n    return 0;\n}\n'
SLOW_COMPILER = '#!/bin/sh\nsleep 1.1\nexec "{real}" "$@"\n'
STALLED_COMPILER = "#!/bin/sh\nexec sleep 60\n"
SILENT_COMPILER = "#!/bin/sh\nexit 0\n"


@dataclass(frozen=True)
class Program:
    signature: str
    body: str
    checks: str = ""
    declarations: str = ""
    more_units: tuple[tuple[str, str], ...] = ()
    nested_header: str = ""

    def context(self, tmp_path, flags):
        header = f"#ifndef W_H\n#define W_H\n#include <stddef.h>\n#include <stdint.h>\n{self.declarations}{self.signature};\n#endif\n"
        ctx = layout_project(
            tmp_path,
            source=f'#include "w.h"\n{self.signature}\n{{\n{self.body}}}\n',
            header=header,
            harness=HARNESS_HEAD + self.checks + HARNESS_TAIL,
            flags=tuple(flags),
            more_sources=self.more_units,
            signature=self.signature,
        )
        rewrite_protected(ctx, NESTED_HEADER, self.nested_header)
        return ctx


DIFFERENCE_OF_SQUARES = Program(
    "float diff(float x, float y)",
    "    return x * x - y * y;\n",
    "    for (int step = 0; step < 4; step++) {\n        float x = (float)step / 10.0f;\n        assert(diff(x, x) == 0.0f);\n    }\n",
)
NOT_A_NUMBER_GUARD = Program(
    "float or_zero(float x)",
    "    if (x != x) {\n        return 0.0f;\n    }\n    return x;\n",
    "    float r = or_zero(nondet_float());\n    assert(r == r);\n",
)
LONG_DOUBLE_ROUND_TRIP = Program(
    "unsigned long long keep(unsigned long long value)",
    "    long double wide = (long double)value;\n    return (unsigned long long)wide;\n",
)
LOCAL_ENUM = Program(
    "int decode(int raw)",
    "    enum code { CODE_A, CODE_B, CODE_C };\n    enum code code = (enum code)raw;\n    return code > CODE_C ? -1 : (int)code;\n",
)
FAST_INTEGER = Program("unsigned long scale(uint_fast16_t sample)", "    return (uint_fast16_t)(sample * 100u);\n")
BUILTIN_SQUARE_ROOT = Program("double root(double x)", "    return __builtin_sqrt(x);\n")
LIBRARY_SQUARE_ROOT = Program("double root(double x)", "    return sqrt(x);\n", declarations="#include <math.h>\n")
SUMMING_LOOP = "    for (int i = 0; i < 64; i++) {\n        sum += cells[i];\n    }\n"
LANES_CHOSEN_BY = "#if {condition}\n#define LANES 8u\n#else\n#define LANES 4u\n#endif\n"
LANE_BODY = "    unsigned char marks[4] = {0, 0, 0, 0};\n    marks[n % LANES] = 1;\n    return (unsigned)marks[0] + marks[1] + marks[2] + marks[3];\n"


def _lanes(condition: str) -> Program:
    declarations = LANES_CHOSEN_BY.format(condition=condition)
    return Program("unsigned lanes(unsigned n)", LANE_BODY, "    assert(lanes(nondet_uint()) == 1u);\n", declarations)


def _under_pragma(pragma: str) -> Program:
    return dataclasses.replace(DIFFERENCE_OF_SQUARES, declarations=f"#pragma {pragma}\n")


def _loop_under(pragma: str) -> Program:
    declarations = f"static inline float total(const float *cells)\n{{\n    float sum = 0;\n#pragma {pragma}\n{SUMMING_LOOP}    return sum;\n}}\n"
    return Program("float twice(const float *cells)", "    return 2 * total(cells);\n", declarations=declarations)


FILE_NAME = Program("unsigned long pick(void)", "    return sizeof name;\n", declarations="static const char name[] = __FILE__;\n")
CLAMP = Program(
    "int clamp(int v)",
    "    if (v < 0) {\n        return 0;\n    }\n    return v > 100 ? 100 : v;\n",
    "    int r = clamp(nondet_int());\n    assert(r >= 0 && r <= 100);\n",
)
OFF_BY_ONE_CLAMP = dataclasses.replace(CLAMP, body=CLAMP.body.replace("? 100", "? 101"))
TIMED_CLAMP = dataclasses.replace(CLAMP, declarations="static const char build_time[] = __TIME__;\n")
SIZE_LIMIT = Program("size_t room(size_t used)", "    return SIZE_MAX - used;\n")
UNROLLED = Program(
    "int clamp(int v)", "    while (v > 100) {\n        v = v - 1000 > 100 ? v - 1000 : 100;\n    }\n    return v;\n"
)

VECTORISED = Program(
    "unsigned total(const unsigned *cells)",
    "    unsigned sum = 0;\n    for (int i = 0; i < 1024; i++) {\n        sum += cells[i];\n    }\n    return sum;\n",
    declarations="#include <stdlib.h>\n#include <string.h>\n",
)
SYSTEM_HEADER_CODE = dataclasses.replace(
    CLAMP,
    declarations='#pragma GCC system_header\n#include "lanes.h"\n',
    nested_header=LANES_CHOSEN_BY.format(condition="defined(__OPTIMIZE__)") + "static const unsigned lanes = LANES;\n",
)
SECOND_UNIT = dataclasses.replace(
    CLAMP, more_units=(("src/second.c", "#ifdef __AVX2__\nint lanes = 8;\n#else\nint lanes = 4;\n#endif\n"),)
)
LAST_LINES = dataclasses.replace(
    CLAMP, body=CLAMP.body + "#ifdef __OPTIMIZE__\n}\nint extra(void)\n{\n    return 1;\n#endif\n"
)
MACROS_OF_BOTH_KINDS = _lanes("defined(_REENTRANT) || defined(__AVX2__)")
OPTIMISED_SIMD = _lanes("defined(__OPTIMIZE__) && defined(__AVX2__)")
ACCEPTED_WITHOUT_THE_STEP = {
    "fma": (DIFFERENCE_OF_SQUARES, ("-mfma",), "add -ffp-contract=off"),
    "fast math": (NOT_A_NUMBER_GUARD, ("-O2", "-ffast-math"), "compile.flags -ffast-math rule out a verified verdict"),
    "avx2 macro": (_lanes("defined(__AVX2__)"), ("-mavx2",), "change the program clang compiles from src/w.c"),
    "optimisation macro": (_lanes("defined(__OPTIMIZE__)"), ("-O2",), "-O2, which CBMC is not given, change the preprocessed text"),
    "either macro": (MACROS_OF_BOTH_KINDS, ("-pthread", "-mavx2"), "-pthread, which CBMC is not given, change the preprocessed text"),
}
OTHER_PROGRAMS = {
    "fma with strict exceptions": (DIFFERENCE_OF_SQUARES, ("-mfma", "-ftrapping-math"), "add -ffp-contract=off"),
    "x86-64-v3": (DIFFERENCE_OF_SQUARES, ("-O2", "-march=x86-64-v3"), "add -ffp-contract=off"),
    "64-bit long double": (LONG_DOUBLE_ROUND_TRIP, ("-mlong-double-64",), "change the program clang compiles from src/w.c"),
    "short enum": (LOCAL_ENUM, ("-fshort-enums",), "change the program clang compiles from src/w.c"),
    "freestanding fast integers": (FAST_INTEGER, ("-ffreestanding",), "change the program clang compiles from src/w.c"),
    "evaluation method": (DIFFERENCE_OF_SQUARES, ("-ffp-eval-method=extended",), "change the program clang compiles from src/w.c"),
    "fma4": (DIFFERENCE_OF_SQUARES, ("-mfma4",), "add -ffp-contract=off"),
    "contraction allowed by a pragma": (
        _under_pragma("clang fp contract(fast)"), ("-mfma", "-ffp-contract=off"), "no pragma that allows contraction"
    ),
    "imprecise by a pragma": (
        _under_pragma("float_control(precise, off)"), ("-mfma", "-ffp-contract=off"), "no pragma that allows contraction"
    ),
    "no errno": (LIBRARY_SQUARE_ROOT, ("-fno-math-errno",), "change the program clang compiles from src/w.c"),
    "no errno, freestanding": (BUILTIN_SQUARE_ROOT, ("-ffreestanding", "-fno-math-errno"), "change the program clang compiles from src/w.c"),
    "both macros": (OPTIMISED_SIMD, ("-O2", "-mavx2"), "-mavx2, which CBMC is not given, change the program"),
    "imprecise by a pragma, without fma": (
        _under_pragma("float_control(precise, off)"), ("-O2",), "changes what #pragma float_control (include/w.h:"
    ),
    "sum reordered by a pragma": (
        _loop_under("clang loop vectorize(enable)"), ("-O2",), "changes what #pragma clang loop (include/w.h:"
    ),
    "sum reordered by a pragma whose option can be a macro": (
        _loop_under("clang loop unroll(enable)"), ("-Os",), "changes what #pragma clang loop (include/w.h:"
    ),
    "file name": (FILE_NAME, ("-fmacro-prefix-map=include/=x/",), "change the program clang compiles from src/w.c"),
    "a value that spells another option": (
        FILE_NAME, ("-fmacro-prefix-map=include/=save-temps/",), "change the program clang compiles from src/w.c"
    ),
    "predefined macro defined and undefined": (
        _lanes("defined(__SSE2__)"), ("-D__SSE2__=1", "-U__SSE2__"), "-U__SSE2__, which CBMC is not given, change the program"
    ),
    "predefined macro defined as its undefined value": (
        _lanes("__SSE2__"),
        ("--define-macro=__SSE2__=0", "--undefine-macro=__SSE2__"),
        "--undefine-macro=__SSE2__, which CBMC is not given, change the program",
    ),
    "project header marked as a system header": (SYSTEM_HEADER_CODE, ("-O2",), "project's own code (include/lanes.h:"),
    "last lines of the unit": (LAST_LINES, ("-O2",), "change the preprocessed text"),
    "second unit": (SECOND_UNIT, ("-mavx2",), "change the program clang compiles from src/second.c"),
}
SAME_PROGRAMS = {
    "every optimisation level": (UNROLLED, ("-O1", "-O2", "-Os")),
    "integers for the host": (CLAMP, ("-O3", "-march=native")),
    "freestanding limits": (SIZE_LIMIT, ("-O2", "-ffreestanding")),
    "data model flags without effect": (CLAMP, ("-fshort-enums", "-malign-double", "-mlong-double-64", "-UPREDEFINED", "-fno-math-errno")),
    "fma without contraction": (DIFFERENCE_OF_SQUARES, ("-O2", "-march=x86-64-v3", "-ffp-contract=off")),
    "avx2 without fma": (DIFFERENCE_OF_SQUARES, ("-O2", "-mavx2")),
    "defaults spelled out and tool output": (DIFFERENCE_OF_SQUARES, ("-mfpmath=sse", "-integrated-as", "-fstack-usage")),
    "embedded bitcode": (DIFFERENCE_OF_SQUARES, ("-fembed-bitcode", "-mavx2")),
    "contraction forbidden by a pragma": (_under_pragma("STDC FP_CONTRACT OFF"), ("-O2", "-mfma")),
    "optimisation switched off": (_lanes("defined(__OPTIMIZE__)"), ("-O0",)),
    "loop pragma without optimisation": (_loop_under("clang loop vectorize(enable)"), ("-fPIC",)),
    "file name kept": (FILE_NAME, ("-fmacro-prefix-map=/build=.",)),
    "vectorised loop and inline functions of the C library": (VECTORISED, ("-O3", "-mavx2")),
    "macro defined again": (_lanes("LIMIT"), ("-DLIMIT=1", "-ULIMIT", "-DLIMIT=1", "-O2")),
    "assertions switched off and on": (_lanes("defined(NDEBUG)"), ("-DNDEBUG", "-UNDEBUG")),
}
HARDENED_RELEASE = (
    "-O2", "-fPIC", "-fstack-protector-strong", "-U_FORTIFY_SOURCE", "-D_FORTIFY_SOURCE=2", "-fzero-call-used-regs=used",
    "-fstrict-flex-arrays=3", "-fmacro-prefix-map=/build=.", "-mprefer-vector-width=256", "-fuse-ld=lld",
)


def _inputs(ctx):
    inputs = prepare_inputs(ctx, cbmc_limits(ctx), [], with_vacuity=False)
    assert isinstance(inputs, ProgramInputs), inputs.summary
    return inputs


def _problem(ctx, invocations=None, *, compiler=None):
    inputs = _inputs(ctx)
    checked = ctx if compiler is None else _with_compiler(ctx, compiler)
    flags = tuple(compile_translation(ctx.spec).not_applied_on(normalize_host_architecture()))
    return unapplied_flags_problem(checked, cbmc_limits(ctx), flags, inputs, [] if invocations is None else invocations)


def _with_compiler(ctx, script: str):
    compiler = ctx.run_dir / "clang-wrapper"
    compiler.write_text(script.format(real=ctx.tools.clang))
    compiler.chmod(compiler.stat().st_mode | stat.S_IXUSR)
    return dataclasses.replace(ctx, tools=dataclasses.replace(ctx.tools, clang=str(compiler)))


@pytest.mark.parametrize("name", ACCEPTED_WITHOUT_THE_STEP)
def test_a_flag_that_makes_the_build_another_program_is_never_a_pass(tmp_path, needs_layout_tools, name):
    program, flags, reason = ACCEPTED_WITHOUT_THE_STEP[name]
    res = run_cbmc(program.context(tmp_path, flags))
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    held = res.details[UNAPPLIED_FLAGS.detail_key]
    assert reason in held and res.summary.endswith(held)


@pytest.mark.parametrize("name", ACCEPTED_WITHOUT_THE_STEP)
def test_without_the_step_the_other_program_passes(tmp_path, needs_layout_tools, monkeypatch, name):
    without_the_unapplied_flag_step(monkeypatch)
    without_the_text_comparison(monkeypatch)
    without_the_word_rule(monkeypatch)
    program, flags, _ = ACCEPTED_WITHOUT_THE_STEP[name]
    res = run_cbmc(program.context(tmp_path, flags))
    assert res.outcome is Outcome.PASS, res.summary


@pytest.mark.parametrize("name", OTHER_PROGRAMS)
def test_a_flag_that_changes_the_compiled_program_is_named(tmp_path, needs_layout_tools, name):
    program, flags, reason = OTHER_PROGRAMS[name]
    problem = _problem(program.context(tmp_path, flags))
    assert problem is not None and problem.outcome is Outcome.INCONCLUSIVE
    assert reason in problem.summary


@pytest.mark.parametrize("name", SAME_PROGRAMS)
def test_a_flag_that_keeps_the_program_is_accepted(tmp_path, needs_layout_tools, name):
    program, flags = SAME_PROGRAMS[name]
    problem = _problem(program.context(tmp_path, flags))
    assert problem is None, problem.summary


def test_a_hardened_release_build_still_passes(tmp_path, needs_layout_tools):
    res = run_cbmc(CLAMP.context(tmp_path, HARDENED_RELEASE))
    assert res.outcome is Outcome.PASS, res.summary
    assert UNAPPLIED_FLAGS.detail_key not in res.details


def test_a_signed_char_request_is_refused_neither_at_approval_nor_by_the_gate(tmp_path, needs_layout_tools):
    ctx = CLAMP.context(tmp_path, ["-fsigned-char"])
    assert static_flag_refusal(ctx.spec) is None
    res = run_cbmc(ctx)
    assert res.outcome is Outcome.PASS, res.summary


def test_the_flags_are_judged_for_the_platform_that_cbmc_reports(tmp_path, needs_layout_tools, monkeypatch):
    monkeypatch.setattr(cbmc_gate, "platform_architecture", lambda _: "arm64")
    res = run_cbmc(CLAMP.context(tmp_path, ["-fsigned-char"]))
    assert res.outcome is Outcome.INCONCLUSIVE and "-fsigned-char" in res.details[UNAPPLIED_FLAGS.detail_key], res.summary


def test_a_counterexample_names_the_flag_that_rules_out_a_verdict(tmp_path, needs_layout_tools):
    ctx = OFF_BY_ONE_CLAMP.context(tmp_path, ["-ffast-math"])
    res = run_cbmc(ctx)
    assert res.outcome is Outcome.FAIL, res.summary
    assert res.summary.startswith("CBMC found") and res.summary.endswith(f". In addition, {static_flag_refusal(ctx.spec)}")


def test_an_inconclusive_verdict_names_the_flag_too(tmp_path, needs_layout_tools):
    ctx = dataclasses.replace(CLAMP, checks="    (void)clamp(1);\n    LEANC_ASSUME(0);\n").context(tmp_path, ["-ffast-math"])
    res = run_cbmc(ctx)
    assert res.outcome is Outcome.INCONCLUSIVE and res.summary.startswith("CBMC verdict inconclusive: ")
    assert res.summary.endswith(f"; {static_flag_refusal(ctx.spec)}")


def test_the_unapplied_flags_are_the_only_cause_of_a_clang_front_end_run(tmp_path, needs_layout_tools):
    res = run_cbmc(CLAMP.context(tmp_path, ["-Wall", "-g"]))
    assert res.outcome is Outcome.PASS, res.summary
    assert not [run for run in res.invocations if FRONT_END_ARGS[0] in run.argv]


CAST_CLANG_WRITES = "#ifdef __clang__\n#define WIDE (double)\n#else\n#define WIDE\n#endif\n"
SCALED = Program(
    "float scaled(float a, float b, float c)",
    "    return (float)(WIDE a * b * c);\n",
    "    assert(scaled(16777216.0f, 16777216.0f, 0.0f) == 0.0f);\n",
    CAST_CLANG_WRITES,
)
KEYWORD_CLANG_DROPS = Program(
    "size_t kept_size(void)",
    "    return sizeof(struct lane);\n",
    declarations="struct lane {\n#ifdef __clang__\n    long(kept);\n#else\n    long _thiscall(kept);\n#endif\n};\n",
)
TEXT_THAT_AGREES_ONLY_UNDER_THE_FLAG = {
    "double evaluation": (SCALED, "-ffp-eval-method=double", "-ffp-eval-method=double, which CBMC is not given, change the program clang compiles"),
    "keyword of an extension": (KEYWORD_CLANG_DROPS, "-fms-extensions", "-fms-extensions are not given to CBMC, and their effect on src/w.c could not"),
}


@pytest.mark.parametrize("program, flag, reason", TEXT_THAT_AGREES_ONLY_UNDER_THE_FLAG.values(), ids=TEXT_THAT_AGREES_ONLY_UNDER_THE_FLAG)
def test_a_flag_that_makes_the_text_of_cbmc_agree_is_compared_on_that_text(tmp_path, needs_layout_tools, program, flag, reason):
    ctx = program.context(tmp_path, [flag])
    assert dict(_inputs(ctx).project_text)["src/w.c"] is Agreement.SAME_IR
    res = run_cbmc(ctx)
    assert res.outcome is Outcome.INCONCLUSIVE and reason in res.summary, res.summary


def test_an_optimisation_level_needs_one_compiler_run_per_unit(tmp_path, needs_layout_tools):
    invocations = []
    assert _problem(CLAMP.context(tmp_path, ["-O2"]), invocations) is None
    assert ["-O2" in invocation.argv for invocation in invocations] == [False]


def test_an_unknown_flag_is_refused_without_a_compiler_run(tmp_path, needs_clang):
    invocations = []
    problem = _problem(CLAMP.context(tmp_path, ["-O2", "-Ofast"]), invocations)
    assert problem is not None and "-Ofast rule out" in problem.summary and invocations == []


def test_a_unit_that_needs_the_flag_to_compile_is_not_compared(tmp_path, needs_clang):
    program = dataclasses.replace(CLAMP, declarations="#ifdef __clang__\n#error for gcc\n#endif\n")
    problem = _problem(program.context(tmp_path, ["-U__clang__"]))
    assert problem is not None and problem.outcome is Outcome.INCONCLUSIVE
    assert "-U__clang__ are not given to CBMC, and their effect on src/w.c could not be measured" in problem.summary


def test_a_request_for_intermediate_files_writes_none_into_the_snapshot(tmp_path, needs_clang):
    ctx = CLAMP.context(tmp_path, ["-save-temps", "--save-temps=obj", "-fstack-usage", "-O2", "-mavx2"])
    files = sorted(ctx.snapshot_dir.rglob("*"))
    problem = _problem(ctx)
    assert problem is None, problem.summary
    assert sorted(ctx.snapshot_dir.rglob("*")) == files


def test_the_clock_does_not_move_between_the_compared_outputs(tmp_path, needs_layout_tools):
    problem = _problem(TIMED_CLAMP.context(tmp_path, ["-mavx2"]), compiler=SLOW_COMPILER)
    assert problem is None, problem.summary


@pytest.mark.parametrize("flag", ["-O2", "-mavx2"])
def test_a_compiler_that_prints_nothing_compares_nothing(tmp_path, needs_layout_tools, flag):
    problem = _problem(CLAMP.context(tmp_path, [flag]), compiler=SILENT_COMPILER)
    assert problem is not None and problem.outcome is Outcome.INCONCLUSIVE
    assert f"{flag} are not given to CBMC, and their effect on src/w.c could not be measured" in problem.summary


def test_a_comparison_that_times_out_is_a_timeout(tmp_path, needs_clang):
    ctx = CLAMP.context(tmp_path, ["-O2"])
    limits = dataclasses.replace(cbmc_limits(ctx), timeout_s=1.0)
    problem = unapplied_flags_problem(_with_compiler(ctx, STALLED_COMPILER), limits, ("-O2",), _inputs(ctx), [])
    assert problem is not None and problem.outcome is Outcome.TIMEOUT


def test_a_spec_without_the_cbmc_gate_is_not_refused(tmp_path, needs_clang):
    spec = CLAMP.context(tmp_path, ["-ffast-math"]).spec
    assert "-ffast-math" in static_flag_refusal(spec)
    assert static_flag_refusal(spec.model_copy(update={"gates": ["compile", "sanitizer"]})) is None
