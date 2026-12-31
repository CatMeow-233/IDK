from __future__ import annotations

import itertools
import re
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from enum_operand_support import SOURCE, DirectRuns, enum_context
from front_end_words_support import run_in

from leanc.backends.cbmc.argv import CHECK_FLAGS
from leanc.backends.cbmc.evaluation_order import open_order
from leanc.backends.cbmc.execution import cbmc_limits
from leanc.backends.cbmc.operand_conversions import ReadUnit, operands_converted, with_arrays_handed_over
from leanc.backends.cbmc.library_models import array_check_model, library_models
from leanc.backends.cbmc.object_sizes import ObjectSizes
from leanc.backends.counterexample.properties import property_class
from leanc.rules.library_models import EXACT_QUOTIENTS, TEXT_ENDS
from leanc.rules.named_arrays import COMPARED_BYTES, has_array_checks
from leanc.rules.stored_arrays import APPENDING
from leanc.rules.writable_literals import literal_test
from leanc.toolchain.tools import find_cbmc, find_clang

OPTIONAL_CHECKS = ("unsigned-overflow", "conversion", "float-overflow", "nan")
SIGNED, WRAP, CONVERSION, INFINITE, ZERO, SHIFT, BOUNDS, NOT_A_NUMBER, TO_INTEGER, TRUTH_VALUE = (
    "signed-overflow", "unsigned-overflow", "conversion", "float-overflow", "div-by-zero", "undefined-shift", "bounds", "nan", "float-to-integer",
    "truth-value",
)
UNDEFINED = frozenset({SIGNED, ZERO, SHIFT, BOUNDS})
CLASS_OF_PROPERTY = {
    "division-by-zero": ZERO, "undefined-shift": SHIFT, "array_bounds": BOUNDS, "pointer_dereference": BOUNDS, "pointer_arithmetic": BOUNDS, "NaN": NOT_A_NUMBER,
}
CLASS_OF_AN_OVERFLOW = (
    ("float to integer", TO_INTEGER), ("type conversion", CONVERSION), ("float", INFINITE), ("unsigned", WRAP), ("signed", SIGNED),
)
CLASS_OF_A_REPORT = (
    ("division by zero", ZERO), ("implicit conversion", CONVERSION), ("unsigned integer overflow", WRAP), ("signed integer overflow", SIGNED),
    ("division of", SIGNED), ("places cannot be represented", SIGNED), ("shift", SHIFT), ("outside the range of representable", TO_INTEGER),
    ("out of bounds", BOUNDS), ("null pointer", BOUNDS), ("offset", BOUNDS), ("insufficient space", BOUNDS), ("not a valid value for type", TRUTH_VALUE),
)
UNSIGNED_NEGATION_RE = re.compile(r"negation of .* type '[^']*unsigned")
SANITIZERS = (
    "-fsanitize=undefined,unsigned-integer-overflow,implicit-conversion,float-divide-by-zero,float-cast-overflow", "-fsanitize-recover=all",
    "-fno-sanitize=alignment",
)
RANGES = {
    "_Bool": (1, False), "char": (8, True), "signed char": (8, True), "unsigned char": (8, False), "short": (16, True), "unsigned short": (16, False),
    "int": (32, True), "unsigned": (32, False), "long": (64, True), "unsigned long": (64, False),
}
FLOATS = {"float": "3e38f", "double": "1.7e308"}
SUFFIXES = {"unsigned": "u", "long": "L", "unsigned long": "UL"}
LARGEST_CONSTANT_DISTANCE = 200
NO_ARRAY, COMPARISONS = ObjectSizes(0, 0, 1, True, True, False), ("strcmp", "strncmp", "strcasecmp", "strncasecmp")
CASES_OF_A_PROGRAM = 400
NATIVE_START = """#include <setjmp.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
static sigjmp_buf after;
static const char *running;
static void stopped(int number) { (void)number; siglongjmp(after, 1); }
#define RUN(name) running = #name; if (!sigsetjmp(after, 1)) name();
#define NATIVE_ERROR(holds, class) if (holds) fprintf(stderr, "%s native %s\\n", running, class);
"""
MODEL_START = "void *malloc(unsigned long); void free(void *);\n"
PROPERTY_RE = re.compile(r"^\[(?P<id>(?P<function>case_\d+)\.[\w-]+\.\d+)\] line \d+ (?P<text>.*): FAILURE$", re.MULTILINE)
REPORT_RE = re.compile(r"^native\.c:(\d+):\d+: runtime error: (.*)$", re.MULTILINE)
NATIVE_ERROR_RE = re.compile(r"^(\w+) native (\S+)$", re.MULTILINE)


@dataclass(frozen=True)
class Shape:
    code: str
    operands: tuple[str, ...] = ()
    native: str = ""
    inputs: tuple[tuple, ...] | None = None


class Difference(NamedTuple):
    code: str
    operands: tuple[str, ...]
    found: str
    inputs: tuple


def limits_of(name: str) -> tuple[int, int]:
    bits, signed = RANGES[name]
    return (-(1 << bits - 1), (1 << bits - 1) - 1) if signed else (0, (1 << bits) - 1)


def number(name: str, value: object) -> str:
    if name not in RANGES or not isinstance(value, int):
        return str(value)
    if name == "int" and value == -(1 << 31):
        return "(-2147483647 - 1)"
    if name == "long" and value == -(1 << 63):
        return "(-9223372036854775807L - 1)"
    return f"{value}{SUFFIXES.get(name, '')}"


def values_of(name: str) -> list:
    if name in FLOATS:
        return ["0.0", "-0.0", "1.5", "-2.0", FLOATS[name], "__builtin_inf()", '__builtin_nan("")']
    low, high = limits_of(name)
    return [value for value in dict.fromkeys((low, low + 1, -1, 0, 1, 7, 33, 128, high - 1, high)) if low <= value <= high]


def pairs_of(names: tuple[str, str]) -> list[tuple]:
    if set(names) <= FLOATS.keys():
        return list(itertools.product(*map(values_of, names)))
    (low, high), (other_low, other_high) = map(limits_of, names)
    pairs = ((high, 1), (low, -1), (low, 1), (1, 0), (7, 33), (high, other_high), (low, other_low), (-1, 2), (0, 1), (3, 5))
    return [(left, right) for left, right in pairs if low <= left <= high and other_low <= right <= other_high]


def _declared(name: str, operand: str, value: object, hidden: bool) -> str:
    if not hidden:
        return f"{name} {operand} = {number(name, value)};"
    source = f"nondet_{name.replace(' ', '_')}"
    return f"{name} {source}(void); {name} {operand} = {source}(); __CPROVER_assume(({operand} ^ 5) == ({number(name, value)} ^ 5));"


def _function(name: str, shape: Shape, inputs: tuple, native: bool) -> str:
    keeps_a_constant_away = any(word in shape.code for word in ("<<", ">>", "[a]"))
    hidden = [not native and keeps_a_constant_away and isinstance(value, int) and not 0 <= value <= LARGEST_CONSTANT_DISTANCE for value in inputs]
    declared = " ".join(map(_declared, shape.operands, "ab", inputs, hidden))
    return f"static void {name}(void) {{ {declared} {shape.code} {shape.native if native else ''} }}"


def _program(cases: list[tuple[Shape, tuple]], declarations: str, native: bool) -> str:
    start = f"{NATIVE_START if native else MODEL_START}{declarations}\n"
    functions = "\n".join(_function(f"case_{index}", shape, inputs, native) for index, (shape, inputs) in enumerate(cases))
    if native:
        signals = "signal(SIGFPE, stopped); signal(SIGSEGV, stopped);"
        return f"{start}{functions}\nint main(void) {{ {signals} {' '.join(f'RUN(case_{index})' for index in range(len(cases)))} return 0; }}\n"
    calls = " ".join(f"if (chosen == {index}) case_{index}();" for index in range(len(cases)))
    return f"{start}{functions}\nint main(void) {{ int chosen; {calls} return 0; }}\n"


def _class_of_a_report(message: str) -> str:
    if message.startswith("negation of"):
        return WRAP if UNSIGNED_NEGATION_RE.match(message) else SIGNED
    return next((found for start, found in CLASS_OF_A_REPORT if start in message), message)


def _class_of_a_failure(identity: str, text: str) -> str:
    found = property_class(identity, text)
    if found == "overflow":
        return next(meaning for word, meaning in CLASS_OF_AN_OVERFLOW if word in text)
    return CLASS_OF_PROPERTY.get(found, found)


def native_errors(directory: Path, cases: list[tuple[Shape, tuple]], declarations: str) -> list[set[str]]:
    text = _program(cases, declarations, native=True)
    (directory / "native.c").write_text(text, encoding="utf-8")
    built = run_in(directory, [str(find_clang()), "-w", "-std=gnu17", *SANITIZERS, "-o", "native", "native.c", "-lm"])
    assert built.returncode == 0, built.stderr[:2000]
    reports = run_in(directory, [str(directory / "native")]).stderr
    first = text.split("\n").index(_function("case_0", *cases[0], native=True)) + 1
    found: list[set[str]] = [set() for _ in cases]
    for line, message in REPORT_RE.findall(reports):
        found[int(line) - first].add(_class_of_a_report(message))
    for name, reported in NATIVE_ERROR_RE.findall(reports):
        found[int(name.removeprefix("case_"))].add(reported)
    return found


def checked_text(directory: Path, text: str, checks: Iterable[str] = OPTIONAL_CHECKS) -> ReadUnit:
    ctx = enum_context(directory)
    [read] = with_arrays_handed_over([operands_converted(ctx, cbmc_limits(ctx), SOURCE, text, ctx.build_dir / "checks", DirectRuns(ctx, []), tuple(checks))])
    return read


def with_order_checks(read: ReadUnit) -> ReadUnit:
    order = open_order([read.tree])
    assert not order.places
    return read.with_order_checks(order.checks_in(SOURCE))


def whole_program(read: ReadUnit, own_models: Collection[str] = ()) -> str:
    assert isinstance(read.text, str), read.text.summary
    added = [literal_test(read.tells.literals)] if read.tells.literals else []
    added += [array_check_model()] if has_array_checks(read.text) else []
    called = {name for name in (*COMPARISONS, *sorted(APPENDING), COMPARED_BYTES, TEXT_ENDS, *EXACT_QUOTIENTS, *own_models) if name in read.text}
    is_seen, needs_models = read.tells.every_text_is_seen, called & {COMPARED_BYTES, TEXT_ENDS, *EXACT_QUOTIENTS, *own_models}
    models = library_models(called, (), malloc_may_fail=False, objects=lambda: NO_ARRAY, every_text_is_seen=is_seen) if needs_models else None
    return "".join([read.text, *added, models.text if models else ""])


def model_errors(
    directory: Path, cases: list[tuple[Shape, tuple]], declarations: str, as_written: bool = False, unwind: int = 3, checks: tuple[str, ...] = OPTIONAL_CHECKS
) -> list[set[str]]:
    text = _program(cases, declarations, native=False)
    if not as_written:
        text = whole_program(checked_text(directory, text, checks))
    (directory / "model.i").write_text(text, encoding="utf-8")
    left_out = {"memory-leak", "enum-range", "pointer-primitive", *OPTIONAL_CHECKS}.difference(checks)
    flags = [flag for check, flag in CHECK_FLAGS.items() if check not in left_out]
    done = run_in(directory, [str(find_cbmc()), "model.i", *flags, "--unwind", str(unwind), "--unwinding-assertions"])
    assert "VERIFICATION" in done.stdout, done.stdout[-1500:] + done.stderr[-1500:]
    found: list[set[str]] = [set() for _ in cases]
    for failure in PROPERTY_RE.finditer(done.stdout):
        found[int(failure["function"].removeprefix("case_"))].add(_class_of_a_failure(failure["id"], failure["text"]))
    return found


def _inputs(shape: Shape) -> Iterable[tuple]:
    if shape.inputs is not None:
        return shape.inputs
    return pairs_of(shape.operands) if len(shape.operands) == 2 else [(value,) for value in values_of(*shape.operands)]


def differences(
    directory: Path, shapes: Iterable[Shape], declarations: str = "", as_written: bool = False
) -> tuple[list[Difference], list[Difference]]:
    every_case = [(shape, inputs) for shape in shapes for inputs in _inputs(shape)]
    missed, unfounded = [], []
    for start in range(0, len(every_case), CASES_OF_A_PROGRAM):
        cases, place = every_case[start : start + CASES_OF_A_PROGRAM], directory / str(start)
        place.mkdir(parents=True)
        errors = zip(cases, native_errors(place, cases, declarations), model_errors(place, cases, declarations, as_written))
        for (shape, inputs), native, model in errors:
            if native & model & UNDEFINED:
                continue
            missed += [Difference(shape.code, shape.operands, found, inputs) for found in sorted(native - model)]
            unfounded += [Difference(shape.code, shape.operands, found, inputs) for found in sorted(model - native)]
    return missed, unfounded
