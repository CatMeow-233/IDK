from __future__ import annotations

import re

import pytest
from check_agreement_support import checked_text, whole_program, with_order_checks
from enum_operand_support import SOURCE
from front_end_words_support import run_in

from leanc.backends.cbmc.library_models import hidden_place_model, known_object_model
from leanc.backends.cbmc.operand_conversions import PointerChecks
from leanc.rules.array_check_functions import ARRAY_STORED, POINTER_MOVED
from leanc.rules.called_pointers import CALLED_POINTER
from leanc.rules.constant_sites import constant_sites
from leanc.rules.float_quotients import UNSURE_QUOTIENT
from leanc.rules.inserted_checks import (
    KNOWN_OBJECT, NO_LENGTH_OF_AN_ARRAY, NO_TRUTH_VALUE, OPEN_ORDER, OUT_OF_RANGE, OUTSIDE_THE_ARRAY, OUTSIDE_THE_NAMED_ARRAY, OUTSIDE_THE_POINTED_ARRAY,
    WRITES_TO_A_LITERAL, ZERO_DIVISOR, without_inserted_sizes,
)
from leanc.rules.parameter_copies import GIVEN_PREFIX
from leanc.rules.pointer_stores import LostStore
from leanc.rules.skipped_variables import OWN_PREFIX
from leanc.rules.union_arrays import MARK_OF_AN_ADDED_RECORD
from leanc.rules.writable_literals import POINTER_TO_A_CONSTANT
from leanc.toolchain.tools import find_cbmc, find_clang

EVERY_CLASS = ("conversion", "enum-range", "float-overflow", "nan", "unsigned-overflow")
TEXT = f"""# 1 "{SOURCE}"
extern int printf(const char *, ...);
enum e {{ A, B, C }};
union u {{ unsigned char byte; _Bool on; }};
struct s {{ float row[2][3]; int cell[2][2]; enum e of; unsigned k : 3; union u u; _Bool loud : 1; unsigned share : 7; }};
static const char *const names[] = {{"scaled"}};
static float risen(float *at) {{ *at += 1; return 2; }}
static int scaled(struct s *p, int i, enum e at, float y, double z)
{{
    float *v = &p->row[0][0];
    int *cells = &p->cell[0][0];
    int kept = -1;
again:;
    int step = i + 1;
    v[at + i] /= y;
    p->row[at - A][i] = (float)(p->row[at][i] / y / z * y);
    *(v + step) = (float)(v[step] * z / y);
    if (kept < 0) {{ kept = (int)(p->row[at][i] / (float)z); goto again; }}
    do cells[step + p->of] = (int)(v[at + i] / y) + (p->u.on ? p->k + 8 : 0); while (cells[step] < 0 && kept > 99);
    int *walk = cells;
    *walk++ += step;
    ++*walk++;
    p->cell[at - A][p->u.byte++ & 1] += (int)(v[i] / y);
    signed char round = 127, rounds[3] = {{-128, 127}}, *turn = rounds;
    struct s next = {{.loud = y > 1, .share = (double)y * 2.5}};
    p->cell[at - A][i & 1] += y / z * p->k + p->row[at][i];
    p->row[(int)(z * 0.5 / 2) & 1][2] /= risen(&p->row[1][2]) * y;
    kept += (int)(p->row[1][2] * 4 + p->row[0][2]);
    p->cell[1][0] /= (float)(next.loud * 0.5f + y / 0.33f);
    kept += round++ + (int)(cells + i - walk) + (int)(next.loud * 4.0f) + --*turn++;
    kept += ++rounds[turn - rounds];
    return cells[step + p->of] + kept + step + cells[0] * cells[1] + (int)(walk - cells) + names[0][0] + next.share + round + (int)(&p->cell[0][0] - walk);
}}
int main(void)
{{
    struct s one = {{{{{{1, 24, 36}}, {{48, 96, 192}}}}, {{{{1, 2}}, {{3, 4}}}}, B, 5, {{TRUTH}}}};
    int result = scaled(&one, ARGUMENTS);
    USE
    return 0;
}}
"""
SIZES = f"""# 1 "{SOURCE}"
struct header {{ unsigned char kind, length; }};
struct packet {{ struct header header; unsigned char body[4]; }};
typedef int lanes __attribute__((vector_size(4 * sizeof(int))));
static const char *const names[] = {{"text"}};
static void put(int *at, lanes *of) {{ *at = 1; *of = (lanes){{0}}; }}
static int filled(unsigned char *frame, double *levels, double by, int (*rows)[2], int i, int (*use)(int *, lanes *), lanes *four)
{{
    *(frame + sizeof(struct header)) = 3;
    *(frame + __builtin_offsetof(struct packet, body)) = 7;
    levels[sizeof(int) - 3] /= by;
    rows[_Alignof(int) - 4][i] = 5;
    put(&rows[sizeof(char)][0], four);
    return use((int *)(frame + sizeof(int)), four + sizeof(char)) + names[0][i];
}}
"""
SHARED = f"""# 1 "{SOURCE}"
void *memcpy(void *, const void *, unsigned long); void __CPROVER_assume(_Bool);
static inline int *picked(int *cells) {{ int *at; at = cells; return at; }}
static inline int *chosen(int *cells) {{ return picked(cells); }}
inline int is_set(const _Bool *flag, int *cells) {{ return *flag ? *chosen(cells) : 0; }}
"""
TOGETHER = f"""# 1 "{SOURCE}"
char *strcpy(char *, const char *);
struct frame {{ unsigned long id; _Bool on; unsigned char kind; unsigned short rest; char name[4], code[4], last; struct frame *next; }};
struct tail {{ unsigned short high; unsigned char on, kind; }};
static const unsigned char kinds[2] = {{5, 6}};
static const unsigned char *kind_of(int i) {{ return &kinds[i & 1]; }}
static char *code_of(struct frame *f) {{ return f->code; }}
static void put(char *to, int at) {{ to[at] = 'x'; }}
static int filled(struct frame *f, int i, unsigned char on, int at)
{{
    struct frame *to = 0;
    for (unsigned at = 0; at < sizeof to; at++) ((unsigned char *)&to)[at] = ((unsigned char *)&f)[at];
    __asm__ volatile("" : : : "memory");
    struct tail tail = {{3, on, *kind_of(i)}};
    *(struct tail *)((unsigned char *)to + 6) = tail;
    if (i > 3) *(unsigned char *)kind_of(i) = 1;
    put(to->name, at < 5 ? at : 0);
    strcpy(code_of(to), at < 5 ? "abc" : "long");
    return (to->on ? 10 : 20) + to->kind + (int)(to->id >> 48) * 100;
}}
int main(void)
{{
    struct frame f = {{0}};
    __CPROVER_assert(filled(ARGUMENTS) == RESULT, "the result of the build");
    return 0;
}}
"""
WITH_LENGTHS = TOGETHER.replace("static const unsigned char kinds[2] = {5, 6};\n", "extern const unsigned char kinds[];\n").replace(
    "int main(void)\n{\n    struct frame f = {0};\n",
    "const unsigned char kinds[] = {5, 6};\nstatic const int two = 2;\nstatic long amount = two;\nstatic const struct frame empty;\n"
    "int main(void)\n{\n    const long count = amount;\n    struct frame list[count];\n    if (count == 2) list[1] = empty;\n",
)
KEPT = f"""# 1 "{SOURCE}"
char *strcat(char *, const char *); char *strcpy(char *, const char *); unsigned long strlen(const char *);
struct frame {{ unsigned long id; _Bool on; unsigned char kind; unsigned short rest; char name[4], code[4], last; }};
struct tail {{ unsigned short high; unsigned char on, kind; }};
struct cursor {{ char *at, *end; }};
static int added(char *to, const char *text) {{ return (int)strlen(strcat(to, text)); }}
static int filled(struct frame *f, struct cursor *c, int i, const char *text)
{{
    int (*add)(char *, const char *) = added;
    struct tail tail = {{3, 1, 9}};
    struct cursor list[2] = {{*c, {{0, 0}}}}, *at = list;
    char *kept = 0;
    c->at += i;
    *c->at++ = 'x';
    *(struct tail *)((unsigned char *)f + 6) = tail;
    for (unsigned k = 0; k < sizeof kept; k++) ((unsigned char *)&kept)[k] = ((unsigned char *)&c->at)[k];
    int length = add(kept, text);
    at++->end = c->end;
    strcpy((at - 1)->end + 1, "e");
    return length * 1000 + f->kind * 100 + (int)(c->at - f->name) * 10 + f->on + (int)(f->id >> 48);
}}
int main(void)
{{
    struct frame f = {{0, 0, 0, 0, "", "c", 'l'}};
    struct cursor c = {{f.name, f.code}};
    __CPROVER_assert(filled(ARGUMENTS) == RESULT && f.name[0] == 'x' && f.code[1] == 'e' && f.last == 'l', "the result of the build");
    return 0;
}}
"""
IN_A_UNION = f"""# 1 "{SOURCE}"
char *strcat(char *, const char *); char *strcpy(char *, const char *); void *memcpy(void *, const void *, unsigned long);
struct text {{ unsigned char length; char letters[70]; unsigned char last; }};
struct frame {{
    unsigned long id; _Bool on; unsigned char kind; unsigned short rest;
    union {{ struct {{ unsigned short length; _Bool seen; }} head; char raw[72]; struct text text; }} as;
    unsigned check;
}};
struct tail {{ unsigned short high; unsigned char on, kind; }};
struct cursor {{ char *at; }};
static int filled(struct frame *f, struct cursor *c, int i, const char *text, _Bool asks)
{{
    struct tail tail = {{3, 1, 9}};
    struct frame copy, *to = &copy;
    char *kept = 0;
    c->at = f->as.raw;
    f->as.head.length = 0x4241;
    char before = f->as.raw[0];
    *(struct tail *)((unsigned char *)f + 6) = tail;
    c->at += i;
    strcpy(c->at, text);
    for (unsigned k = 0; k < sizeof kept; k++) ((unsigned char *)&kept)[k] = ((unsigned char *)&c->at)[k];
    strcat(kept, "!");
    memcpy(to, f, sizeof *to);
    to->as.text.length = 7;
    return (int)(to->id >> 48) * 10000 + (before == 'A') * 1000 + to->as.raw[0] + (asks && f->as.head.seen) * 500;
}}
int main(void)
{{
    struct frame f = {{0}};
    struct cursor c;
    f.check = 1280;
    __CPROVER_assert(filled(ARGUMENTS) == RESULT && f.check == 1280 && *c.at == 'a', "the result of the build");
    return 0;
}}
"""
CALLS = f"""# 1 "{SOURCE}"
char *strcpy(char *, const char *); unsigned long strlen(const char *);
struct frame {{ int id; char name[4], code[4], last; _Bool on; }};
typedef long (*step)(struct frame, int);
static long added(struct frame f, int n);
static const step steps[2] = {{added, 0}};
static long added(struct frame f, int n)
{{
    char *at = f.name;
    const char **kept, *text = f.on ? TEXT : "c";
    kept = &text;
    long sum = 0;
    if (!n) goto end;
    long own = steps[n == 5](f, n - 1), *held = &own;
    if (n > 1) sum = *held + steps[0](f, n - 2) * f.id;
    else {{ int *p = &f.id; at[1] = 0; *p += 1; own = *p == f.id && steps[n == 5](f, 0) > 0 ? steps[n == 5](f, 0) * 2 + added(f, 0) : -1; sum = *held; }}
end:
    strcpy(at, *kept);
    return n ? sum : (long)strlen(at) + f.id;
}}
int main(void)
{{
    struct frame f = {{5, "", "", 'l', 1}};
    *(unsigned char *)&f.on = TRUTH;
    __CPROVER_assert(added(f, ROUNDS) == RESULT && f.id == 5 && f.name[0] == 0, "the result of the build");
    return 0;
}}
"""
WITHOUT_AN_ASSUMPTION = "int own(int *cells) { _Bool on = 1; int *kept; kept = cells; return is_set(&on, kept); }\n"
WITH_AN_ASSUMPTION = "int main(void) { _Bool on = 1, copy; int cells[1] = {3}; memcpy(&copy, &on, 1); __CPROVER_assume(is_set(&copy, cells)); return 0; }\n"
MANDATORY = (ZERO_DIVISOR, OUTSIDE_THE_ARRAY, OUT_OF_RANGE, NO_TRUTH_VALUE, UNSURE_QUOTIENT)
WITH_AND_WITHOUT_POINTER_CHECKS = pytest.mark.parametrize("pointers", [False, True])
FAILED_RE = re.compile(r"^\[\S+\] line \d+ (.*): FAILURE$", re.MULTILINE)
SOUND = ["1, A, 2.0f, 4.0", "1, B, 0.25f, 2.0", "0, B, 4.0f, 8.0"]
WRONG = {
    "0, B, -0.0f, 8.0": ZERO_DIVISOR,
    "0, C, 4.0f, 8.0": OUTSIDE_THE_ARRAY,
    "1, B, 1e-9f, 1e-9": OUT_OF_RANGE,
    "1, A, 0.25f, 1e-320": UNSURE_QUOTIENT,
}


def _program(arguments: str, use: str, truth: str = "1") -> str:
    return TEXT.replace("{TRUTH}", f"{{{truth}}}").replace("ARGUMENTS", arguments).replace("USE", use)


def _failures(tmp_path, text: str, *, pointers: bool) -> set[str]:
    read = with_order_checks(checked_text(tmp_path / "project", text, EVERY_CLASS))
    checks = PointerChecks.WITHOUT_OFFSETS
    checked = whole_program(read.with_pointer_checks(checks)) + known_object_model(checks, frozenset({'"text"'})) if pointers else whole_program(read)
    assert (KNOWN_OBJECT in checked) is pointers and OPEN_ORDER in checked
    return _failures_of(tmp_path, checked)


def _failures_of(tmp_path, program: str, unwind: int = 3) -> set[str]:
    (tmp_path / "unit.i").write_text(program, encoding="utf-8")
    done = run_in(tmp_path, [str(find_cbmc()), "unit.i", "--unwind", str(unwind), "--unwinding-assertions"])
    assert "VERIFICATION" in done.stdout, done.stdout[-800:] + done.stderr[-800:]
    return set(FAILED_RE.findall(done.stdout))


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@WITH_AND_WITHOUT_POINTER_CHECKS
@pytest.mark.parametrize("arguments", SOUND)
def test_the_checked_text_computes_what_the_build_does(tmp_path, arguments, pointers):
    (tmp_path / "native.c").write_text(_program(arguments, 'printf("%d", result);'), encoding="utf-8")
    built = run_in(tmp_path, [str(find_clang()), "-w", "-fsanitize=undefined", "-fno-sanitize-recover=all", "-o", "native", "native.c"])
    assert built.returncode == 0, built.stderr
    result = run_in(tmp_path, ["./native"])
    assert result.returncode == 0, result.stderr
    agrees = f'__CPROVER_assert(result == {result.stdout}, "the result of the build");'
    assert _failures(tmp_path, _program(arguments, agrees), pointers=pointers) == set()


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@WITH_AND_WITHOUT_POINTER_CHECKS
@pytest.mark.parametrize("arguments", WRONG)
def test_each_check_still_reports_its_error(tmp_path, arguments, pointers):
    assert WRONG[arguments] in _failures(tmp_path, _program(arguments, ""), pointers=pointers)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@WITH_AND_WITHOUT_POINTER_CHECKS
def test_a_wrong_truth_value_is_still_reported(tmp_path, pointers):
    assert _failures(tmp_path, _program(SOUND[0], "", truth="2"), pointers=pointers) == {NO_TRUTH_VALUE}


@pytest.mark.usefixtures("needs_clang")
@WITH_AND_WITHOUT_POINTER_CHECKS
def test_no_inserted_check_adds_a_size_constant(tmp_path, pointers):
    read = checked_text(tmp_path / "project", SIZES, EVERY_CLASS)
    checked = whole_program(read.with_pointer_checks(PointerChecks.COPIED_POINTERS) if pointers else read)
    assert all(failure in checked for failure in (WRITES_TO_A_LITERAL, UNSURE_QUOTIENT, OUTSIDE_THE_ARRAY))
    found = constant_sites(without_inserted_sizes(checked), str, before_conversion=SIZES)
    assert [site.text for site in found] == [site.text for site in constant_sites(SIZES, str)] and len(found) == 8


@pytest.mark.usefixtures("needs_clang")
@WITH_AND_WITHOUT_POINTER_CHECKS
def test_the_text_of_the_inductive_gate_holds_every_mandatory_check(tmp_path, pointers):
    read = checked_text(tmp_path, _program(SOUND[0], ""), EVERY_CLASS)
    checked = read.with_pointer_checks(PointerChecks.COPIED_POINTERS) if pointers else read
    counted = {check: checked.text.count(check) for check in MANDATORY}
    assert min(counted.values()) > 0
    assert {check: checked.mandatory_checks_beside(read.tells).count(check) for check in MANDATORY} == counted


@pytest.mark.usefixtures("needs_clang")
def test_a_function_that_several_files_define_gets_the_same_checks_in_each(tmp_path):
    editable = checked_text(tmp_path / "editable", SHARED + WITHOUT_AN_ASSUMPTION, EVERY_CLASS)
    harness = checked_text(tmp_path / "harness", SHARED + WITH_AN_ASSUMPTION, EVERY_CLASS)
    program = editable.tells | harness.tells
    first, second = (read.text_beside(program).rpartition("\nint ")[0] for read in (editable, harness))
    assert first == second and "__CPROVER_havoc_object(&at)" in first and NO_TRUTH_VALUE in first
    assert NO_TRUTH_VALUE in editable.mandatory_checks_beside(program) and NO_TRUTH_VALUE not in editable.text


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("checks", [PointerChecks.NONE, PointerChecks.COPIED_POINTERS, PointerChecks.WITHOUT_OFFSETS])
@pytest.mark.parametrize(
    "arguments, result, failures",
    [
        ("&f, 1, 1, 3", 316, set()),
        ("&f, 0, 0, 3", 325, set()),
        ("&f, 1, 1, 3", 16, {"the result of the build"}),
        ("&f, 1, 2, 3", 316, {NO_TRUTH_VALUE}),
        ("&f, 5, 1, 3", 316, {WRITES_TO_A_LITERAL}),
        ("&f, 1, 1, 4", 316, {OUTSIDE_THE_POINTED_ARRAY}),
        ("&f, 1, 1, 5", 316, {OUTSIDE_THE_NAMED_ARRAY}),
    ],
)
def test_the_checks_of_a_copied_pointer_a_store_across_members_a_flag_a_table_and_two_helpers_stand_together(tmp_path, checks, arguments, result, failures):
    text = TOGETHER.replace("ARGUMENTS", arguments).replace("RESULT", str(result))
    read = checked_text(tmp_path / "project", text, EVERY_CLASS)
    every_store = {LostStore(SOURCE, line, "filled") for line in range(1, text.count("\n"))}
    checked = read.with_exact_stores(every_store).with_pointer_checks(checks)
    model = known_object_model(checks, read.tells.literals) if checks.are_made else ""
    assert _failures_of(tmp_path, whole_program(checked) + hidden_place_model() + model, unwind=9) == failures


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("checks", [PointerChecks.NONE, PointerChecks.COPIED_POINTERS, PointerChecks.WITHOUT_OFFSETS])
@pytest.mark.parametrize(
    "arguments, result, failures",
    [
        ("&list[1], 1, 1, 3", 316, set()), ("&list[1], 1, 1, 3", 16, {"the result of the build"}), ("&list[1], 1, 2, 3", 316, {NO_TRUTH_VALUE}),
        ("&list[1], 1, 1, 4", 316, {OUTSIDE_THE_POINTED_ARRAY}), ("&list[1], 1, 1, 5", 316, {OUTSIDE_THE_NAMED_ARRAY}),
    ],
)
def test_they_stand_together_on_a_table_and_a_list_whose_lengths_are_written(tmp_path, checks, arguments, result, failures):
    text = WITH_LENGTHS.replace("ARGUMENTS", arguments).replace("RESULT", str(result))
    read = checked_text(tmp_path / "project", text, EVERY_CLASS)
    assert "kinds[2]" in read.text and NO_LENGTH_OF_AN_ARRAY in read.text and "(1 ? ((int)2) : (two))" in read.text
    every_store = {LostStore(SOURCE, line, "filled") for line in range(1, text.count("\n"))}
    checked = read.with_exact_stores(every_store).with_pointer_checks(checks)
    model = known_object_model(checks, read.tells.literals) if checks.are_made else ""
    assert _failures_of(tmp_path, whole_program(checked) + hidden_place_model() + model, unwind=9) == failures


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("checks", [PointerChecks.NONE, PointerChecks.COPIED_POINTERS, PointerChecks.WITHOUT_OFFSETS])
@pytest.mark.parametrize("arguments, result, failures", [
    ('&f, &c, 0, "ab"', 2914, set()), ('&f, &c, 0, ""', 914, set()), ('&f, &c, 0, "ab"', 14, {"the result of the build"}),
    ('&f, &c, 0, "abc"', 3914, {OUTSIDE_THE_NAMED_ARRAY}),
])
def test_the_checks_of_a_kept_a_moved_and_a_copied_pointer_stand_beside_a_store_across_members(tmp_path, checks, arguments, result, failures):
    text = KEPT.replace("ARGUMENTS", arguments).replace("RESULT", str(result))
    read = checked_text(tmp_path / "project", text, EVERY_CLASS)
    assert ARRAY_STORED in read.text and POINTER_MOVED in read.text
    every_store = {LostStore(SOURCE, line, "filled") for line in range(1, text.count("\n"))}
    checked = read.with_exact_stores(every_store).with_pointer_checks(checks)
    model = known_object_model(checks, read.tells.literals) if checks.are_made else ""
    assert _failures_of(tmp_path, whole_program(checked) + hidden_place_model() + model, unwind=9) == failures


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("checks", [PointerChecks.NONE, PointerChecks.COPIED_POINTERS, PointerChecks.WITHOUT_OFFSETS])
@pytest.mark.parametrize("arguments, result, failures", [
    ('&f, &c, 0, "ab\\1", 1', 31507, set()), ('&f, &c, 66, "abcd", 0', 31007, set()), ('&f, &c, 0, "abc", 0', 31097, {"the result of the build"}),
    ('&f, &c, 67, "abcd", 0', 31007, {OUTSIDE_THE_NAMED_ARRAY}), ('&f, &c, 0, "abc", 1', 31507, {NO_TRUTH_VALUE}),
])
def test_the_checks_of_a_kept_pointer_stand_beside_a_long_array_that_is_set_apart(tmp_path, checks, arguments, result, failures):
    text = IN_A_UNION.replace("ARGUMENTS", arguments).replace("RESULT", str(result))
    read = checked_text(tmp_path / "project", text, EVERY_CLASS)
    assert ARRAY_STORED in read.text and POINTER_MOVED in read.text and MARK_OF_AN_ADDED_RECORD in read.text
    every_store = {LostStore(SOURCE, line, "filled") for line in range(1, text.count("\n"))}
    checked = read.with_exact_stores(every_store).with_pointer_checks(checks)
    model = known_object_model(checks, read.tells.literals) if checks.are_made else ""
    assert _failures_of(tmp_path, whole_program(checked) + hidden_place_model() + model, unwind=9) == failures


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("checks", [PointerChecks.NONE, PointerChecks.COPIED_POINTERS, PointerChecks.WITHOUT_OFFSETS])
@pytest.mark.parametrize("text, truth, rounds, result, failures", [
    ('"ab"', 1, 0, 7, set()), ('"ab"', 1, 1, 24, set()), ('"abc"', 0, 3, 156, set()), ('"ab"', 1, 2, 7, {"the result of the build"}),
    ('"abcd"', 1, 0, 9, {OUTSIDE_THE_NAMED_ARRAY}), ('"ab"', 2, 0, 7, {NO_TRUTH_VALUE}), ('"ab"', 1, 5, 0, {"NULL"}),
])
def test_the_checks_stand_together_in_a_copy_of_a_parameter_a_called_table_a_moved_declaration_and_a_recursion(tmp_path, checks, text, truth, rounds, result, failures):
    code = CALLS.replace("TEXT", text).replace("TRUTH", str(truth)).replace("ROUNDS", str(rounds)).replace("RESULT", str(result))
    read = checked_text(tmp_path / "project", code, EVERY_CLASS)
    inserted = (GIVEN_PREFIX, "__typeof__(long) own; ", OWN_PREFIX, "{ sum = ", f"({{ ({{ __auto_type {CALLED_POINTER}")
    assert all(part in read.text for part in inserted)
    every_store = {LostStore(SOURCE, line, "added") for line in range(1, code.count("\n"))}
    checked = read.with_exact_stores(every_store).with_pointer_checks(checks)
    model = known_object_model(checks, read.tells.literals) if checks.are_made else ""
    found = _failures_of(tmp_path, whole_program(checked) + hidden_place_model() + model, unwind=9)
    assert {"NULL" if failure.startswith("dereferenced function pointer") else failure for failure in found} == failures


def test_the_name_of_a_const_object_is_no_text_to_compare():
    texts, checks = frozenset({'"a text"'}), PointerChecks.COPIED_POINTERS
    assert known_object_model(checks, texts | {f"{POINTER_TO_A_CONSTANT}src_2f_w_2e_c_0_0_kinds"}) == known_object_model(checks, texts)
    assert known_object_model(checks, frozenset()) != known_object_model(checks, texts)
