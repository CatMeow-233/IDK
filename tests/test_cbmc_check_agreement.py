from __future__ import annotations

import pytest
from check_agreement_support import (
    BOUNDS, CONVERSION, FLOATS, INFINITE, NOT_A_NUMBER, RANGES, SHIFT, SIGNED, WRAP, ZERO, Difference, Shape, differences, limits_of, number,
)

pytestmark = pytest.mark.usefixtures("needs_cbmc", "needs_clang")

ARITHMETIC = ("+", "-", "*", "/", "%")
BITWISE = ("&", "|", "^", "<<", ">>")
TYPES = tuple(name for name in RANGES if name != "_Bool")
WIDE_TYPES = ("int", "unsigned", "long", "unsigned long")
MIXED = (("int", "unsigned"), ("long", "unsigned"), ("unsigned", "long"), ("unsigned char", "int"), ("int", "unsigned long"))
CONTEXTS = (
    "if (@) {{ }}", "while (@) {{ break; }}", "for (int i = 0; i < 1; i++, (void)(@)) {{ }}", "switch (@) {{ default: break; }}", "long r = b > 0 ? (long)(@) : 0;",
    "if (b > 0 && (@)) {{ }}", "if (b <= 0 || (@)) {{ }}", "take(@);", "through(@);", "long r[3] = {{[1] = @}};", "struct box r = {{.wide = @}};",
    "long r = ({{ long inside = @; inside; }});", "long r = (0, (@));", "long r; r = (@);", "long r = 0; r |= (@);", "(void)grid[1][(@) & 1];",
    "unsigned long r = sizeof(@);", "if (0) {{ (void)(@); }}", "_Bool r = (@);", "volatile long r = (@);", "__builtin_prefetch((char *)0 + ((@) & 0));",
    "long r = __builtin_expect((@) != 0, 1);", "long r = __builtin_expect(1, (@));",
    "return (void)(@);", "return b > 0 ? (void)(@) : (void)0;", "b > 0 ? (void)(@) : (void)0;", "long r = ((@), 0);", "(void)({{ (@); }});",
)
CONTEXT_OPERATIONS = ("a + b", "a - b", "a * b", "a / b", "a % b", "-a", "a++", "a -= b")
CONTEXT_INPUTS = {"int": ((2147483647, 1), (-2147483648, -1), (5, 3), (3, 0)), "unsigned": ((4294967295, 1), (3, 5), (0, 0), (5, 0))}
DECLARATIONS = """struct box { int head; int cell[4]; int tail; long wide; int last[2]; };
struct fields {
    unsigned low : 3; int sign : 3; unsigned count : 31; unsigned full : 32; unsigned long far : 5; long below : 5; unsigned long wide : 40;
    signed char tiny : 3; unsigned short part : 12; unsigned long most : 64;
};
enum mode { OFF, ON, HIGH = 7 }; enum side { LEFT = -1, MIDDLE };
struct marked { enum mode mode : 3; struct fields in; };
static const int grid[2][3];
static struct box shelf; static struct box shelves[2];
static void take(long value) { (void)value; }
static void (*through)(long) = take;
static struct fields same(struct fields given) { return given; }
"""
FIELDS = {"low": (3, 0), "sign": (3, 1), "count": (31, 0), "full": (32, 0), "far": (5, 0), "below": (5, 1), "wide": (40, 0), "tiny": (3, 1), "part": (12, 0)}
WAYS_TO_STORE = ("struct fields s; s.{f} = a;", "struct fields s = {{.{f} = a}}; (void)s;", "struct marked s = {{.in = {{.{f} = a}}}}; (void)s;")
WAYS_TO_READ = ("{t} r = s.{f}; (void)r;", "(void)({t})s.{f};", "{t} r = (0, s.{f}); (void)r;", "{t} r = ({{ s.{f}; }}); (void)r;", "{t} r = a ? s.{f} : s.{f}; (void)r;", "{t} r = same(s).{f}; (void)r;", "{t} r = __extension__ s.{f}; (void)r;")
INDEXES = {
    "int": (-2147483648, -2, -1, 0, 1, 2, 3, 4, 5, 2147483647), "long": (-1 << 63, -1 << 62, -1 << 60, 0, 1 << 62), "unsigned long": (0, 1 << 60, 1 << 63, (1 << 64) - 1),
}
BOX = "struct box *p = &shelf; "
INDEXED = {
    "int local[4] = {0}; (void)local[a];": 4, "int local[4]; local[a] = 1;": 4, "(void)a[shelf.cell];": 4, "(void)shelf.cell[a];": 4, "shelf.cell[a] = 1;": 4,
    "(void)shelf.last[a];": 2, "(void)grid[1][a];": 3, "(void)grid[0][a];": 3, "(void)grid[a][0];": 2, "(void)shelves[1].cell[a];": 4,
    "(void)shelves[a].head;": 2, BOX + "(void)p->cell[a];": 4, BOX + "p->cell[a] = 1;": 4, BOX + "(void)(*p).cell[a];": 4, "(void)(&shelves[1])->cell[a];": 4,
    "int (*row)[3] = (int (*)[3])grid; (void)row[0][a];": 3, "(void)(*(shelves + 1)).cell[a];": 4, "(void)*grid[a];": 2,
    "int *p = &shelf.cell[a]; (void)p;": 5, "const int *p = &grid[1][a]; (void)p;": 4, "int local[4]; int *p = &local[a]; (void)p;": 5,
    BOX + "int *q = &p->cell[a]; (void)q;": 5, "int *p = &shelves[a].tail; (void)p;": 2, "const int *p = grid[a]; (void)p;": 3,
    BOX + "(void)*&p->cell[a];": 4, BOX + "*&p->cell[a] = 1;": 4, BOX + "int *q = &*&p->cell[a]; (void)q;": 5, "(void)(&shelves[a])->head;": 2, "const int *p = &(&shelves[a])->head; (void)p;": 2,
    "struct box taken = shelf; if (a >= 0 && a < 4 && taken.cell[a]) { }": 0, "(void)(a < 0 || a > 3 ? 0 : shelf.cell[a]);": 0,
}
NOT_REPORTED_BY_CLANG = {CONVERSION, SHIFT}


def missed_forms(found: list[Difference]) -> set[tuple[str, str]]:
    return {(difference.code, difference.found) for difference in found}


def changed(target: str, value: str = "a") -> str:
    return f'NATIVE_ERROR((__int128)({target})({value}) != (__int128)({value}), "{CONVERSION}")'


def outside(low: int, high: int, value: str = "a", found: str = CONVERSION) -> str:
    return f'NATIVE_ERROR((__int128)({value}) < (__int128){number("long", low)} || (__int128)({value}) > (__int128){high}UL, "{found}")'


def field_limits(name: str) -> tuple[int, int]:
    bits, signed = FIELDS[name]
    return (-(1 << bits - 1), (1 << bits - 1) - 1) if signed else (0, (1 << bits) - 1)


def field_inputs(name: str) -> tuple[tuple, ...]:
    low, high = field_limits(name)
    return tuple((value,) for value in sorted({low, low + 1, -1, 0, 1, high // 2, high - 1, high}) if low <= value <= high)


def of_floats(result: str) -> str:
    finite = "__builtin_isfinite(a) && __builtin_isfinite(b)"
    numbers = "!__builtin_isnan(a) && !__builtin_isnan(b)"
    return (
        f'NATIVE_ERROR(__builtin_isinf({result}) && {finite}, "{INFINITE}") NATIVE_ERROR(__builtin_isnan({result}) && {numbers}, "{NOT_A_NUMBER}")'
    )


def test_no_error_of_an_integer_operation_is_missed(tmp_path):
    shapes = [Shape(f"(void)(a {sign} b);", (name, name)) for name in TYPES for sign in (*ARITHMETIC, *BITWISE)]
    shapes += [Shape(f"(void)(a {sign} b);", pair) for pair in MIXED for sign in (*ARITHMETIC, "<<", ">>")]
    shapes += [Shape(f"a {sign}= b;", (name, other)) for name in TYPES for other in ("int", "unsigned") for sign in (*ARITHMETIC, *BITWISE)]
    shapes += [Shape(f"(void)({sign}a);", (name,)) for name in RANGES for sign in "-~!+"]
    missed, unfounded = differences(tmp_path, shapes)
    assert missed == []
    assert {found for _, _, found, _ in unfounded} == NOT_REPORTED_BY_CLANG


def test_no_error_of_a_step_is_missed_but_a_narrow_unsigned_one_has_two_names(tmp_path):
    missed, unfounded = differences(tmp_path, [Shape(code, (name,)) for name in RANGES for code in ("a++;", "--a;", f"{name} r = a++;")])
    assert {found for _, _, found, _ in missed} == {CONVERSION} and {found for _, _, found, _ in unfounded} == {WRAP}
    assert {operands for _, operands, _, _ in missed} == {("unsigned char",), ("unsigned short",)}
    assert sorted(difference._replace(found="") for difference in missed) == sorted(difference._replace(found="") for difference in unfounded)


def test_no_changed_value_of_a_conversion_is_missed(tmp_path):
    ways = ("{t} r = a; (void)r;", "(void)({t})a;", "{t} r; r = a; (void)r;", "{t} r[2] = {{0, a}}; (void)r;", "switch (({t})a) {{ default: break; }}")
    shapes = [
        Shape(way.format(t=target), (source,), changed(target)) for source in RANGES for target in TYPES if source != target for way in ways
    ]
    assert differences(tmp_path, shapes) == ([], [])


def test_no_changed_value_of_a_conversion_to_an_enum_is_missed(tmp_path):
    ways = ("enum {t} r = a; (void)r;", "(void)(enum {t})a;", "struct marked s = {{(enum mode)(a & 7)}}; enum {t} r = (enum {t})a; (void)r; (void)s;")
    limits = {"mode": (0, 4294967295), "side": (-2147483648, 2147483647)}
    shapes = [Shape(way.format(t=name), (source,), outside(*limits[name])) for source in WIDE_TYPES for name in limits for way in ways]
    shapes += [Shape("struct marked s; s.mode = a; (void)s;", (source,), outside(0, 7)) for source in WIDE_TYPES]
    assert differences(tmp_path, shapes, DECLARATIONS) == ([], [])


def test_no_error_of_a_bit_field_is_missed(tmp_path):
    stores = [
        Shape(way.format(f=name), (source,), outside(*field_limits(name))) for name in FIELDS for source in WIDE_TYPES for way in WAYS_TO_STORE
    ]
    reads = [
        Shape(f"struct fields s = {{0}}; s.{name} = a; {way.format(f=name, t=target)}", ("long",), outside(*limits_of(target), f"s.{name}"), field_inputs(name))
        for name in FIELDS for target in TYPES for way in WAYS_TO_READ
    ]
    computed = [
        Shape(f"struct fields s = {{0}}; s.{name} = a; (void)({code.format(f=name)});", ("long",), "", field_inputs(name))
        for name in FIELDS for code in ("-s.{f}", "s.{f} + 1u", "s.{f} - 1", "s.{f} * 3", "1 << s.{f}", "7 / s.{f}")
    ]
    assert differences(tmp_path, [*stores, *reads, *computed], DECLARATIONS)[0] == []


def test_no_error_is_missed_wherever_an_expression_stands(tmp_path):
    shapes = [
        Shape(context.replace("{{", "{").replace("}}", "}").replace("@", operation), (name, name), "", CONTEXT_INPUTS[name])
        for name in CONTEXT_INPUTS for context in CONTEXTS for operation in CONTEXT_OPERATIONS
    ]
    assert differences(tmp_path, shapes, DECLARATIONS)[0] == []


@pytest.mark.parametrize("as_written", [False, True])
def test_every_index_outside_the_array_that_the_code_names_is_found(tmp_path, as_written):
    shapes = [
        Shape(code, (kind,), outside(0, limit - 1, found=BOUNDS) if limit else "", tuple((index,) for index in indexes))
        for code, limit in INDEXED.items() for kind, indexes in INDEXES.items()
    ]
    missed, unfounded = differences(tmp_path, shapes, DECLARATIONS, as_written)
    assert {found.found for found in unfounded} <= ({CONVERSION} if as_written else set()) and bool(missed) is as_written
    if as_written:
        before_the_member = {inputs for code, kind, _, inputs in missed if code == "(void)shelf.cell[a];" and kind == ("int",)}
        behind_the_member = {inputs for code, _, _, inputs in missed if code == BOX + "(void)p->cell[a];"}
        assert before_the_member == {(-1,)} and {(-1,), (4,), (5,)} <= behind_the_member
        assert ("int local[4]; local[a] = 1;", ("unsigned long",), BOUNDS, ((1 << 64) - 1,)) in missed


def test_no_error_of_a_floating_operation_is_missed(tmp_path):
    shapes = [
        Shape(f"{name} r = a {sign} b; (void)r;", (name, name), of_floats(f"({name})(a {sign} b)")) for name in FLOATS for sign in "+-*/"
    ]
    shapes += [Shape(f"{name} r = a; r {sign}= b; (void)r;", (name, name), of_floats(f"({name})(a {sign} b)")) for name in FLOATS for sign in "+-/"]
    shapes += [Shape("float r = a; (void)r;", ("double",), f'NATIVE_ERROR(__builtin_isfinite(a) && __builtin_isinf((float)a), "{INFINITE}")')]
    shapes += [Shape(f"{target} r = a; (void)r;", (name,)) for name in FLOATS for target in ("int", "unsigned", "long", "unsigned char")]
    missed, unfounded = differences(tmp_path, shapes)
    assert missed == [] and {found for _, _, found, _ in unfounded} <= {NOT_A_NUMBER, CONVERSION}
    assert {code for code, _, found, _ in unfounded if found == NOT_A_NUMBER} <= {f"{name} r = a / b; (void)r;" for name in FLOATS} | {
        f"{name} r = a; r /= b; (void)r;" for name in FLOATS
    }


def test_what_cbmc_misses_in_the_text_as_written(tmp_path):
    shapes = [
        Shape("(void)-a;", ("unsigned",)), Shape("a++;", ("unsigned char",)), Shape("float r = a; (void)r;", ("double",), f'NATIVE_ERROR(a > 1e300, "{INFINITE}")'),
        Shape("double r = a / b; (void)r;", ("double", "double")), Shape("double r = a * b; (void)r;", ("double", "double"), of_floats("a * b")),
        Shape("struct fields s; s.low = a; (void)s;", ("unsigned",), outside(0, 7)), Shape("enum mode r = a; (void)r;", ("int",)),
        Shape("__builtin_prefetch((char *)0 + 7 / a);", ("int",)), Shape("(void)(a + b);", ("int", "int")),
    ]
    missed, unfounded = differences(tmp_path, shapes, DECLARATIONS, as_written=True)
    assert missed_forms(missed) == {
        ("(void)-a;", WRAP), ("a++;", CONVERSION), ("float r = a; (void)r;", INFINITE), ("double r = a / b; (void)r;", ZERO),
        ("double r = a * b; (void)r;", NOT_A_NUMBER), ("struct fields s; s.low = a; (void)s;", CONVERSION), ("enum mode r = a; (void)r;", CONVERSION),
        ("__builtin_prefetch((char *)0 + 7 / a);", ZERO),
    }
    assert Difference("(void)-a;", ("unsigned",), WRAP, (0,)) in unfounded
