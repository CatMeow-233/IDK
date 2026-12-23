from __future__ import annotations

from dataclasses import dataclass

import pytest
from record_layout_support import (
    HARNESS,
    HARNESS_FILE,
    PLAIN_HEADER,
    SOURCE_FILE,
    layout_project,
    without_the_layout_step,
    without_the_operand_conversions,
)

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.operand_conversions import OPERAND_RULE_ID, NO_OPERAND_AGREEMENT, SHORT_ENUMS_PROBLEM, SIGN_STILL_READ
from leanc.backends.cbmc.gate import OPERAND_AGREEMENT
from leanc.foundation.models import StageResult
from leanc.foundation.status import Outcome, Status

pytestmark = [pytest.mark.usefixtures("needs_cbmc"), pytest.mark.usefixtures("needs_toolchain")]

TAGGED = "enum w_mode { W_OFF, W_ON };"
BELOW_EVERY_MODE = "{operand} - 2 >= 0"
OUTSIDE = 2000
BODY = (
    '#include "w.h"\n{declarations}\nunsigned w_tally(const unsigned char *table, size_t count)\n{{\n'
    "    {objects}\n    return {condition} ? {outside}u : (unsigned)count;\n}}\n"
)
CONVERTED_DIR = "verify_converted"
OPTIONAL_CHECKS = ["unsigned-overflow", "conversion"]


@dataclass(frozen=True)
class Shape:
    declarations: str
    objects: str
    operand: str = "mode"
    condition: str = BELOW_EVERY_MODE
    flags: tuple[str, ...] = ()
    header: str = PLAIN_HEADER
    harness: str = HARNESS

    def run(self, tmp_path, **changes) -> StageResult:
        condition = self.condition.format(operand=self.operand)
        source = BODY.format(declarations=self.declarations, objects=self.objects, condition=condition, outside=OUTSIDE)
        return run_cbmc(layout_project(tmp_path, source=source, header=self.header, harness=self.harness, flags=self.flags, **changes))


PICK = "count == 1 ? W_ON : W_OFF"
FALSE_SUCCESSES = {
    "tagged": Shape(TAGGED, f"enum w_mode mode = {PICK};"),
    "typedef of an unnamed enumeration": Shape("typedef enum { W_OFF, W_ON } w_mode;", f"w_mode mode = {PICK};"),
    "member of an unnamed enumeration": Shape(
        "struct w_state { enum { W_OFF, W_ON } mode; };", f"struct w_state state = {{ {PICK} }};", "state.mode"
    ),
    "typeof": Shape(TAGGED, f"enum w_mode first = {PICK}; __typeof__(first) mode = first;"),
    "result of a function": Shape(f"{TAGGED}\nstatic enum w_mode w_next(size_t count) {{ return {PICK}; }}", "(void)table;", "w_next(count)"),
    "declared in the header": Shape("", f"enum w_mode mode = {PICK};", header=PLAIN_HEADER.replace("#endif", f"{TAGGED}\n#endif")),
    "array index": Shape(
        TAGGED, f"static const unsigned char low[4] = {{0}}; enum w_mode mode = {PICK};", condition="low + 2 + (mode - 1) > low + 4"
    ),
    "explicit conversion to a wider type": Shape(
        TAGGED, "enum w_mode mode = (enum w_mode)(count + 0xfffffff0u);", condition="(long)mode >= 0"
    ),
    "packed": Shape(
        "typedef enum __attribute__((packed)) { W_LOW, W_HIGH = 200 } w_level;", "w_level mode = count == 1 ? W_HIGH : W_LOW;", condition="mode > 100"
    ),
    "operand of an enumerator": Shape(f"{TAGGED}\nenum {{ W_LAST = ((enum w_mode)0 - 1 > 0) ? 9 : 2 }};", "(void)table;", condition="W_LAST > 5"),
    "enumerator after one that does not fit int": Shape(
        "enum { W_ALL = 0xffffffffu, W_FIRST = 1 };", "(void)table;", condition="(int)count - 5 - W_FIRST < 0"
    ),
    "division in place": Shape(TAGGED, "enum w_mode mode = (enum w_mode)(count + 0xfffffff0u); mode /= 2;", condition="mode + 0L > 0"),
}
HARNESS_WITH_ENUM = HARNESS.replace("int main(void)\n{", f"{TAGGED}\nint main(void)\n{{\n    enum w_mode mode = nondet_bool() ? W_ON : W_OFF;")
HONEST_SOURCE = """#include "w.h"
enum w_op { W_NOP, W_READ = 1, W_WRITE = 2, W_SYNC = 4 };
typedef enum { W_LOW, W_MID, W_TOP, W_COUNT } w_level;
struct w_entry { w_level level : 4; unsigned used : 4; enum w_op ops; };
static int w_compare(w_level a, w_level b) { return a - b; }
static const char *w_name(w_level level) { switch (level) { case W_LOW: return "low"; case W_MID: return "mid"; default: return "top"; } }
unsigned w_tally(const unsigned char *table, size_t count)
{
    unsigned total = 0;
    struct w_entry entry = {W_MID, 1u, (enum w_op)(W_READ | W_WRITE)};
    entry.ops = (enum w_op)(entry.ops & ~W_WRITE);
    entry.ops |= W_SYNC;
    for (w_level level = W_LOW; level < W_COUNT; level++) {
        if (level < (w_level)count) {
            const unsigned char *item = table;
            item += level;
            total += *item;
        }
    }
    int previous = entry.level - 1;
    int earlier = W_LOW - 1;
    if (previous < 0 || earlier >= 0 || w_compare(W_LOW, W_MID) >= 0 || w_name(entry.level)[0] != 'm') {
        return 5000u;
    }
    return (entry.ops & W_WRITE) || entry.ops != (W_READ | W_SYNC) ? 6000u : total;
}
"""


def _held(res: StageResult, fragment: str) -> None:
    problem = res.details[OPERAND_AGREEMENT.detail_key]
    assert fragment in problem and NO_OPERAND_AGREEMENT in problem, problem
    assert OPERAND_RULE_ID in {item.rule_id for item in res.diagnostics}


@pytest.mark.parametrize("shape", FALSE_SUCCESSES.values(), ids=FALSE_SUCCESSES.keys())
def test_an_enum_operand_is_computed_as_the_build_computes_it(tmp_path, shape):
    res = shape.run(tmp_path)
    assert res.outcome is Outcome.FAIL and res.status is Status.COUNTEREXAMPLE_FOUND, res.summary
    assert "total <= 4u * 255u" in res.summary


def test_without_the_conversions_the_gate_passes(tmp_path, monkeypatch):
    without_the_operand_conversions(monkeypatch)
    assert FALSE_SUCCESSES["tagged"].run(tmp_path).outcome is Outcome.PASS


def test_ordinary_enum_code_passes(tmp_path):
    ctx = layout_project(tmp_path, source=HONEST_SOURCE)
    ctx.spec.verification.checks = []
    res = run_cbmc(ctx)
    assert res.outcome is Outcome.PASS, res.summary
    assert OPERAND_AGREEMENT.detail_key not in res.details
    assert any(f"/{CONVERTED_DIR}/src/w.i" in argument for argument in res.details["argv"]["verify"])


def test_enum_code_with_the_conversions_written_out_passes_the_optional_arithmetic_checks(tmp_path):
    ctx = layout_project(tmp_path, source=HONEST_SOURCE.replace("a - b", "(int)a - (int)b").replace("~W_WRITE", "~(unsigned)W_WRITE"))
    ctx.spec.verification.checks = OPTIONAL_CHECKS
    res = run_cbmc(ctx)
    assert res.outcome is Outcome.PASS, res.summary


@pytest.mark.parametrize("mode_type", ["enum w_mode", "unsigned"])
def test_a_requested_overflow_check_fails_for_an_enum_operand_as_for_unsigned_int(tmp_path, mode_type):
    source = BODY.format(
        declarations=TAGGED, objects=f"{mode_type} mode = {PICK}; unsigned below = mode - 1; (void)below; (void)table;", condition="count > 9", outside=OUTSIDE
    )
    ctx = layout_project(tmp_path, source=source)
    ctx.spec.verification.checks = OPTIONAL_CHECKS[:1]
    res = run_cbmc(ctx)
    assert res.outcome is Outcome.FAIL and "arithmetic overflow on unsigned - in" in res.summary, res.summary


def test_the_harness_is_converted_like_the_code(tmp_path, monkeypatch):
    harness = HARNESS_WITH_ENUM.replace("assert(total <= 4u * 255u)", "assert(mode - 1 < 0 || mode == W_ON)")
    honest = Shape("", "(void)table;", "count", "{operand} > 9", harness=harness)
    assert honest.run(tmp_path / "converted").outcome is Outcome.FAIL
    without_the_operand_conversions(monkeypatch)
    assert honest.run(tmp_path / "as-written").outcome is Outcome.PASS


def test_the_vacuity_run_reads_the_converted_text_with_the_probes(tmp_path):
    harness = HARNESS_WITH_ENUM.replace('LEANC_REACH("called");', 'if (mode + 1 > 0) { LEANC_REACH("called"); }')
    res = Shape("", "(void)table;", "count", "{operand} > 9", harness=harness).run(tmp_path)
    assert res.outcome is Outcome.PASS, res.summary
    texts = [next(tmp_path.glob(f"run/build/cbmc/{mode}_converted/harness/w_harness.i")).read_text() for mode in ("verify", "vacuity")]
    assert all("if (((unsigned int)(mode)) + 1 > 0)" in text for text in texts)
    assert ["leanc_reach" in text for text in texts] == [False, True]


def test_an_unproved_conversion_never_passes_and_never_hides_a_counterexample(tmp_path):
    harness = HARNESS_WITH_ENUM.replace("    enum w_mode mode", "    __typeof__((enum w_mode)0 - 1) wide = 0; (void)(wide - 1 < 0); enum w_mode mode")
    passing = Shape("", "(void)table;", "count", "{operand} > 9", harness=harness).run(tmp_path / "passing")
    assert passing.outcome is Outcome.ERROR and passing.status is Status.TOOL_ERROR, passing.summary
    _held(passing, SIGN_STILL_READ)
    failing = Shape("", "(void)table;", "count", "{operand} > 3", harness=harness).run(tmp_path / "failing")
    assert failing.outcome is Outcome.FAIL, failing.summary
    _held(failing, SIGN_STILL_READ)


def test_short_enums_in_a_function_never_pass(tmp_path, monkeypatch):
    without_the_layout_step(monkeypatch)
    res = Shape("", "enum { W_OFF } mode = W_OFF; (void)mode;", "count", "{operand} > 9", flags=("-fshort-enums",)).run(tmp_path)
    assert res.outcome is Outcome.ERROR, res.summary
    _held(res, SHORT_ENUMS_PROBLEM)


def test_enumeration_constants_alone_start_no_compiler(tmp_path):
    source = '#include "w.h"\nenum { W_LIMIT = 9 };\nunsigned w_tally(const unsigned char *table, size_t count)\n{\n    (void)table;\n    return count > W_LIMIT ? 2000u : 0u;\n}\n'
    res = run_cbmc(layout_project(tmp_path, source=source))
    assert res.outcome is Outcome.PASS, res.summary
    of_the_step = [run.argv for run in res.invocations if run.argv[-1] not in (SOURCE_FILE, HARNESS_FILE)]
    assert not any("-emit-llvm" in argv or "-ast-dump=json" in argv for argv in of_the_step)
