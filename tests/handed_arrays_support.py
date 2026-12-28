from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from pathlib import Path

from check_agreement_support import checked_text, whole_program
from front_end_words_support import run_in

from leanc.rules.inserted_checks import BEHIND_THE_OBJECT, OUTSIDE_THE_ARRAY, OUTSIDE_THE_NAMED_ARRAY, OUTSIDE_THE_POINTED_ARRAY
from leanc.toolchain.tools import find_cbmc

DECLARATIONS = """typedef unsigned long size_t;
char *strcpy(char *, const char *); char *strcat(char *, const char *); void *memset(void *, int, size_t); void *memcpy(void *, const void *, size_t); size_t strlen(const char *);
void *malloc(size_t); void free(void *); int puts(const char *); int printf(const char *, ...); int snprintf(char *, size_t, const char *, ...); int strcmp(const char *, const char *); int strncmp(const char *, const char *, size_t);
struct inner { char code[4]; };
struct item { int id; char name[4], full[8], rows[3][4]; struct inner inner; char word[8]; int last, rest[8]; };
struct point { int x, y; }; struct node { char key[4]; int value; }; struct nodes { struct node list[3]; int end[12]; }; struct pool { size_t used; char data[16]; int end; }; struct flexible { int id; char data[1]; };
struct shape { int id; struct point at[3]; int cells[2][3]; int last; union { char bytes[4]; int number; } mark; };
static const struct item ab = {7, "ab", "abcdefg", {"ab", "ab", "ab"}, {"ab"}, "abcdefg", 9};
"""
HELPERS = {
    "set": "static void set@(char *d, const char *s) { strcpy(d, s); }",
    "add": "static void add@(char *d, const char *s) { strcat(d, s); }",
    "fill": "static void fill@(void *d, size_t n) { memset(d, 1, n); }",
    "old": "static void old@(n, d) size_t n; char *d; { memset(d, 1, n); }",
    "size": "static size_t size@(const char *s) { return strlen(s); }",
    "same": "static char *same@(char *s) { return s; }",
    "place": "static char *place@(struct item *p, int is_full) { if (is_full) return p->full; return p->name; }",
    "row": "static char *row@(struct item *p, int k) { return p->rows[k]; }",
    "rows": "static char (*rows@(struct item *p))[4] { return p->rows; }",
    "clear": "static void clear@(char (*rows)[4], size_t n) { memset(rows[0], 0, n); }",
    "behind": "static void behind@(char *d, const char *s) { d++; set@(d, s); }",
    "deep": "static int deep@(char *d, const char *s, int n) { if (n > 0) return deep@(d, s, n - 1); strcpy(d, s); return n; }",
    "chosen": "static char *chosen@(char *s, char *other, int k) { char *at = s; if (k) s = other; return k ? s + 1 : at + 1; }",
    "pair": "static struct inner pair@(char *one, char *two, const char *s) { struct inner in = {\"in\"}; strcpy(two, s); memset(one, 1, 4); return in; }",
    "of": "static struct item *of@(char *full) { return (struct item *)(full - __builtin_offsetof(struct item, full)); }",
    "wipe": "static void wipe@(char *full) { struct item *p = of@(full); memset(p, 0, sizeof *p); }",
    "more": "static void more@(const char *s, ...) { __builtin_va_list list; __builtin_va_start(list, s); strcpy(__builtin_va_arg(list, char *), s); __builtin_va_end(list); }",
    "held": "static char *held@; static char *kept@(void) { return held@; }",
    "store": "static void store@(char *d, const char *s, int n) { for (int i = 0; i < n; i++) d[i] = s[i]; }",
    "step": "static void step@(char *d, const char *s) { while ((*d++ = *s++)); }",
    "count": "static int count@(const char *s) { const char *at = s; while (*at) ++at; return at - s; }",
    "sum": "static int sum@(const void *data, size_t n) { const unsigned char *b = data; int s = 0; while (n--) s += *b++; return s; }",
    "total": "static int total@(const struct point *at, int n) { int s = 0; for (const struct point *end = at + n; at != end; at++) s += at->x; return s; }",
    "zero": "static void zero@(int *v, int n) { while (n > 0) v[--n] = 0; }",
    "mark": "static void mark@(char (*rows)[4], int n) { for (int i = 0; i < n; i++) rows[i][1] = (*(rows + i))[2] = 1; }",
    "cell": "static void cell@(char (*rows)[4], int n) { char *at; char (*all)[4]; all = rows; at = all[0]; at[n] = 1; }",
    "swap": "static void swap@(char *one, char *two) { char kept = *one; *one = *two; *two = kept; }",
    "node": "static struct node *node@(const char *key) { return (struct node *)key; }",
    "touch": "static void touch@(struct node *n) { n->value = 1; }",
    "either": "static struct node *either@(struct node *list, char *key) { return list ? list + 1 : *key ? (struct node *)key : list; }",
    "take": "static void *take@(struct pool *p, size_t n) { if (n > sizeof p->data - p->used) return 0; void *at = p->data + p->used; p->used += n; return at; }",
    "entry": "static void entry@(struct node *list, int k, const char *s) { strcpy(list[k].key, s); }",
    "line": "static void line@(char (*rows)[4], int k, const char *s) { strcpy(rows[k], s); }",
    "next": "static struct node *next@(struct nodes *all, int k) { return all->list + k; }",
    "key": "static char *key@(struct node *list, int k) { return list[k].key; }",
    "pick": "static char *pick@(char (*rows)[4], int k) { return rows[k]; }",
    "first": "static void first@(char (*rows)[4], int k) { store@(rows[k], \"ab\", 3); }",
    "flat": "static void flat@(char *all, int k, const char *s) { strcpy(all + 4 * k, s); }",
    "find": "static int find@(const struct node *list, int n, const char *key) { int k = 0; while (k < n && strcmp(list[k].key, key)) k++; return k; }",
    "table": "static void (*table@[2])(char *, const char *) = {set@, add@};",
}
SIZES = range(1, 9)
OBJECTS = "struct item r = ab, *p = &r; char big[64] = {0}; const char *text = &\"aaaaaaaaaaaa\"[12 - b];"
Cases = dict[str, Callable[[int], bool]]
ANY_POINTED_ARRAY = f"(?:{OUTSIDE_THE_POINTED_ARRAY}|{BEHIND_THE_OBJECT})"
ANY_ARRAY = f"(?:{OUTSIDE_THE_ARRAY}|{OUTSIDE_THE_NAMED_ARRAY}|{ANY_POINTED_ARRAY})"


def program_of(cases: list[tuple[str, int]]) -> str:
    functions = []
    for at, (code, size) in enumerate(cases):
        used, body = [], f"static void case@(void) {{ int b = {size}; {OBJECTS} {code} }}"
        for name, helper in reversed(HELPERS.items()):
            if re.search(rf"\b(?:{name}|{name.replace('held', 'kept')})@", "".join([body, *used])):
                used.insert(0, helper)
        functions += [part.replace("@", f"_{at}") for part in (*used, body)]
    calls = " ".join(f"if (chosen == {at}) case_{at}();" for at in range(len(cases)))
    return "\n".join([DECLARATIONS, *functions, f"int main(void) {{ int chosen; {calls} return 0; }}\n"])


def wrongly_judged(directory: Path, expected: Cases, failure: str, sizes: Iterable[int] = SIZES) -> list[tuple[str, int]]:
    cases = [(code, size) for code in expected for size in sizes]
    (directory / "model.i").write_text(whole_program(checked_text(directory, program_of(cases), ())), encoding="utf-8")
    done = run_in(directory, [str(find_cbmc()), "model.i", "--unwind", "18", "--unwinding-assertions", "--object-bits", "14"])
    assert "VERIFICATION" in done.stdout and re.search(r"\.unwind\..*FAILURE", done.stdout) is None, done.stdout[-1500:]
    failed = {int(at) for at in re.findall(rf"^\[[a-z]+_(\d+)\.assertion\.\d+\] .*{failure}: FAILURE$", done.stdout, re.MULTILINE)}
    return [case for at, case in enumerate(cases) if (at in failed) != expected[case[0]](case[1])]
