from __future__ import annotations

import re
from pathlib import Path

import pytest
from check_agreement_support import checked_text, whole_program
from enum_operand_support import SOURCE
from front_end_words_support import run_in

from leanc.backends.cbmc.library_models import library_models, model_sections
from leanc.backends.cbmc.object_sizes import ObjectSizes
from leanc.rules.inserted_checks import OUTSIDE_THE_NAMED_ARRAY
from leanc.rules.library_models import OVERLAPPING_TEXTS
from leanc.toolchain.tools import find_cbmc, find_clang

APPENDS, PADS, IS_LIMITED = 1, 2, 4
WAYS = {"strcpy": 0, "strncpy": PADS | IS_LIMITED, "strcat": APPENDS, "strncat": APPENDS | IS_LIMITED}
ORACLE = """
enum { DEFINED, OVERLAP, OUTSIDE };
static int expected(unsigned char *bytes, int to, int from, int appends, int pads, unsigned long n)
{
    int kept = 0, copied = 0;
    while (appends && to + kept < SIZE && bytes[to + kept] != 0) kept++;
    while ((unsigned long)copied < n && from + copied < SIZE && bytes[from + copied] != 0) copied++;
    int read = copied + ((unsigned long)copied < n), end = to + kept + (pads ? (int)n : copied + 1);
    if (to + kept == SIZE || from + read > SIZE || end > SIZE) return OUTSIDE;
    if (read > 0 && from < end && to < from + read) return OVERLAP;
    for (int i = to + kept, k = 0; i < end; i++, k++) bytes[i] = k < copied ? bytes[from + k] : 0;
    return DEFINED;
}
"""
NATIVE_MODELS = """
typedef unsigned long __CPROVER_size_t;
extern char room[];
extern int overlaps;
#define __CPROVER_POINTER_OFFSET(p) ((p) - room)
#define __CPROVER_POINTER_OBJECT(p) 0
#define __CPROVER_assert(holds, text) (overlaps |= !(holds))
"""
NATIVE = f"""
#include <stdio.h>
#include <string.h>
enum {{ SIZE = 7, TEXTS = 2187 }};
{ORACLE}
{"".join(f"char *own_{name}(char *, const char *{', unsigned long' if way & IS_LIMITED else ''}); " for name, way in WAYS.items())}
char room[4096];
int overlaps;
#define CALL(to, from, n) (way == {WAYS["strcpy"]} ? COPY(to, from) : way == {WAYS["strncpy"]} ? FILL(to, from, n) : way == {WAYS["strcat"]} ? ADD(to, from) : ADD_SOME(to, from, n))
static void own(int way, char *to, char *from, unsigned long n)
{{
#define COPY own_strcpy
#define FILL own_strncpy
#define ADD own_strcat
#define ADD_SOME own_strncat
    CALL(to, from, n);
}}
#undef COPY
#undef FILL
#undef ADD
#undef ADD_SOME
static void of_the_library(int way, char *to, char *from, unsigned long n)
{{
#define COPY strcpy
#define FILL strncpy
#define ADD strcat
#define ADD_SOME strncat
    CALL(to, from, n);
}}
int main(void)
{{
    static const int ways[] = {{{", ".join(map(str, WAYS.values()))}}};
    long seen[4][3] = {{{{0}}}}, wrong = 0;
    for (int f = 0; f < 4; f++) for (int text = 0; text < TEXTS; text++) for (int to = 0; to < SIZE; to++) for (int from = 0; from < SIZE; from++)
    for (unsigned long n = 0; n <= (ways[f] & {IS_LIMITED} ? SIZE : 0); n++) {{
        char before[SIZE], after[SIZE], kept[SIZE + 1];
        for (int i = 0, k = text; i < SIZE; i++, k /= 3) before[i] = "\\0ab"[k % 3];
        memcpy(after, before, SIZE);
        int found = expected((unsigned char *)after, to, from, ways[f] & {APPENDS}, ways[f] & {PADS}, ways[f] & {IS_LIMITED} ? n : -1ul);
        seen[f][found]++;
        if (found == OUTSIDE) continue;
        memset(room, 0, sizeof room);
        memcpy(room, before, SIZE);
        overlaps = 0;
        own(ways[f], room + to, room + from, n);
        wrong += overlaps != (found == OVERLAP);
        if (found == OVERLAP) continue;
        memcpy(kept, before, SIZE);
        kept[SIZE] = 'z';
        of_the_library(ways[f], kept + to, kept + from, n);
        wrong += memcmp(room, after, SIZE) || room[SIZE] || memcmp(kept, after, SIZE) || kept[SIZE] != 'z';
    }}
    for (int f = 0; f < 4; f++) printf("%ld %ld\\n", seen[f][DEFINED], seen[f][OVERLAP]);
    return wrong != 0;
}}
"""
SOME_OF_EACH = 20000


def test_every_overlap_in_a_small_buffer_is_judged_as_the_bytes_that_are_read_and_written_say(tmp_path, needs_clang):
    sections = model_sections()
    names = "".join(f"#define {name} own_{name}\n" for name in WAYS)
    (tmp_path / "models.c").write_text(NATIVE_MODELS + names + "".join(sections[name] for name in ("leanc_every_text_is_seen", "leanc_bytes_apart", *WAYS)), encoding="utf-8")
    (tmp_path / "buffer.c").write_text(NATIVE, encoding="utf-8")
    built = run_in(tmp_path, [str(find_clang()), "-O1", "-fno-builtin", "-w", "buffer.c", "models.c", "-o", "buffer"])
    assert built.returncode == 0, built.stderr
    done = run_in(tmp_path, ["./buffer"])
    counts = [int(number) for number in done.stdout.split()]
    assert done.returncode == 0 and len(counts) == 2 * len(WAYS) and min(counts) > SOME_OF_EACH, counts


PROGRAM = """# 1 "{source}"
typedef unsigned long size_t;
char *strcpy(char *, const char *); char *strcat(char *, const char *); size_t strlen(const char *); void *malloc(size_t);
char *strncpy(char *, const char *, size_t); char *strncat(char *, const char *, size_t);
unsigned nondet_unsigned(void);
_Bool is_apart = 1;
struct user {{ short id; char first[4], full[6]; short end; }};
struct message {{ int id; union {{ char text[8]; long number; struct {{ char tag[3], rest[5]; }} parts; }} as; }};
static char *full_name(struct user *user, unsigned at) {{ return user->full + at; }}
static void set(char *to, const char *from, size_t n) {{ char *back = {call}; __CPROVER_assert(back == to, "result"); }}
enum {{ SIZE = {size} }};
{oracle}
int main(void)
{{
    unsigned a = nondet_unsigned(), b = nondet_unsigned();
    size_t n = nondet_unsigned();
    {declared}
    __CPROVER_assume(a < {steps[0]} && b < {steps[1]} && n <= 6);
    unsigned char *bytes = (unsigned char *){whole}, before[SIZE], after[SIZE];
    char *to = {to}, *from = {given};
    for (int i = 0; i < SIZE; i++) before[i] = after[i] = bytes[i];
    int found = expected(after, __CPROVER_POINTER_OFFSET(to), __CPROVER_POINTER_OFFSET(from), {appends}, {pads}, {limit});
    __CPROVER_assume(found != OUTSIDE);
    set(to, from, n);
    for (int i = 0; i < SIZE; i++) __CPROVER_assert(found == OVERLAP || bytes[i] == after[i], "every byte");
    __CPROVER_assert(is_apart == (found == DEFINED), "verdict");
    __CPROVER_assert(found != DEFINED, "reached apart");
    __CPROVER_assert(found != OVERLAP, "reached an overlap");
    return 0;
}}
"""
USER, HEAP_USER = "struct user u;", "struct user *u = malloc(sizeof *u);"
SHAPES = {
    "a buffer": ("char u[9];", 9, "u", (9, 9), "u + a", "&u[b]"),
    "two members": (USER, 14, "&u", (6, 4), "u.full + a", "u.first + b"),
    "back to an earlier member": (USER, 14, "&u", (4, 6), "&u.first[a]", "u.full + b"),
    "one member": (USER, 14, "&u", (6, 6), "u.full + a", "u.full + b"),
    "rows of a table": ("char u[3][4];", 12, "u", (3, 3), "u[a]", "u[b]"),
    "places in rows": ("char u[3][4];", 12, "u", (12, 12), "&u[a % 3][a / 3]", "u[b % 3] + b / 3"),
    "structs of a list": ("struct user u[2];", 28, "u", (2, 12), "u[a].first", "u[b % 2].full + b / 2"),
    "a block of the heap": (HEAP_USER, 14, "u", (6, 4), "u->full + a", "u->first + b"),
    "a place that a function returns": (USER, 14, "&u", (6, 4), "full_name(&u, a)", "(&u)->first + b"),
    "views of a union": ("struct message u;", 16, "&u", (5, 8), "u.as.parts.rest + a", "u.as.text + b"),
    "integers as bytes": ("int u[3];", 12, "u", (12, 12), "(char *)u + a", "(char *)&u[b % 3] + b / 4"),
}
NO_ARRAY = ObjectSizes(0, 0, 1, True, True, False)
FAILURES_RE = re.compile(r"^\[\S+\] (?:line \d+ )?(.*): FAILURE$", re.MULTILINE)


def _failures(directory: Path, shape: str, name: str) -> set[str]:
    declared, size, whole, steps, to, given = SHAPES[shape]
    way = WAYS[name]
    text = PROGRAM.format(
        source=SOURCE, oracle=ORACLE, declared=declared, size=size, whole=whole, steps=steps, to=to, given=given, appends=way & APPENDS, pads=way & PADS,
        limit="n" if way & IS_LIMITED else "-1ul", call=f"{name}(to, from{', n' if way & IS_LIMITED else ''})",
    )
    read = checked_text(directory, text, ())
    program = whole_program(read)
    if f"\nchar *{name}(char *dst" not in program:
        program += library_models({name}, (), malloc_may_fail=False, objects=lambda: NO_ARRAY, every_text_is_seen=read.tells.every_text_is_seen).text
    noted = re.sub(rf'__CPROVER_assert\(([^;]*),\s+"{name} src/dst overlap"\);', r"{ extern _Bool is_apart; is_apart = is_apart && (\1); }", program)
    assert noted != program
    (directory / "model.i").write_text(noted, encoding="utf-8")
    done = run_in(directory, [str(find_cbmc()), "model.i", "--unwind", str(size + 2), "--unwinding-assertions"])
    assert "VERIFICATION" in done.stdout, done.stdout[-1500:] + done.stderr[-1500:]
    return set(FAILURES_RE.findall(done.stdout)) - {OUTSIDE_THE_NAMED_ARRAY}


@pytest.mark.parametrize("name", WAYS)
@pytest.mark.parametrize("shape", SHAPES)
def test_two_texts_of_one_object_overlap_only_where_a_byte_is_read_and_written(tmp_path, needs_cbmc, needs_clang, shape, name):
    assert _failures(tmp_path, shape, name) == {"reached apart", "reached an overlap"}


def test_the_four_functions_name_an_overlap_in_the_same_words():
    assert {text for name in WAYS for text in re.findall(r'"(\w+ src/dst overlap)"', model_sections()[name])} == OVERLAPPING_TEXTS
