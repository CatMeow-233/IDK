from __future__ import annotations

from pathlib import Path

from known_object_support import cbmc, own_models, read_unit

from leanc.backends.cbmc.library_models import pointer_parts_model, with_noted_stores
from leanc.backends.cbmc.output import PROPERTY_HOLDS
from leanc.rules.pointer_parts import WatchedCode, watched_code

ASSERTED = '__CPROVER_assert(is_whole, "every pointer that the program reads was written as a whole");'
LOOPS_OVER_A_RECORD = ("--unwindset", "copy.0:17,copy_back.0:17,swap.0:17,clear.0:17,bzero.0:33")
DECLARATIONS = """# 1 "src/impl.c"
typedef unsigned long size; void *malloc(size); void *realloc(void *, size); void free(void *); void *memcpy(void *, const void *, size); void *memmove(void *, const void *, size);
void *memset(void *, int, size); void bzero(void *, size); char *strcpy(char *, const char *); char *strncpy(char *, const char *, size); char *strcat(char *, const char *);
char *strncat(char *, const char *, size); int snprintf(char *, size, const char *, ...); int sprintf(char *, const char *, ...); long strtol(const char *, char **, int); int nondet_int(void); _Bool nondet_bool(void);
struct bits { unsigned low : 5, high : 11; }; struct point { int x, y; };
union as { int number; const char *text; double real; struct point at; struct bits bits; _Bool flag; unsigned long word; };
struct token { int kind; union as as; }; struct job { char id[4]; int room; const char *name; int count, more; struct job *next; };
struct entry { int id; const char *name; }; union slot { union slot *next; char text[16]; }; union turned { const char *text; struct { int low, high; }; struct { unsigned all : 32, rest : 32; } bits; };
extern _Bool leanc_found_a_part; static char text[4] = "one"; static struct token one; static struct job job; static struct entry entry;
static int first(struct token t) { return t.as.text != 0; } static struct token same(struct token t) { return t; } static struct token given(void) { return one; }
static int second(struct token a, struct token b) { return b.as.text != 0; } static int either(struct token t, int n) { return t.as.text != 0 || n; }
static struct token number(int n) { struct token t; t.kind = 1; t.as.number = n; return t; } static struct token name(const char *at) { return (struct token){2, {.text = at}}; }
static int value(struct token t) { return t.kind == 1 ? t.as.number : t.as.text != 0; } static int shown(const struct token *t) { return t->as.text != 0; }
static void copy(void *to, const void *from, size n) { unsigned char *t = to; const unsigned char *f = from; for (size i = 0; i < n; i++) t[i] = f[i]; }
static void copy_back(char *to, const char *from, size n) { while (n-- > 0) *to++ = *from++; }
static void copy_words(void *to, const void *from, size n) { int *t = to; const int *f = from; for (size i = 0; i < n; i++) t[i] = f[i]; }
static void swap(void *a, void *b, size n) { char *x = a, *y = b; for (size i = 0; i < n; i++) { char kept = x[i]; x[i] = y[i]; y[i] = kept; } }
static void swap_by_memcpy(void *a, void *b, size n) { char kept[16]; memcpy(kept, a, n); memcpy(a, b, n); memcpy(b, kept, n); }
static void clear(void *at, size n) { char *bytes = at; for (size i = 0; i < n; i++) bytes[i] = 0; } static void set(int *at, int n) { *at = n; }
static struct token chosen(int depth, struct token t) { return depth ? chosen(depth - 1, t) : t; } static int named(const struct entry *e) { return e->name != 0; } static int looked(const struct job *j) { return (j->name != 0) + (j->next != 0); }
static struct token joined(struct token a, struct token b) { if (a.kind == 1 && b.kind == 1) a.as.number += b.as.number; return a; }
"""
CUT = "one = name(text); if (rare) one.as.number = n;"
READS_A_PART = {
    "a number in a union": f"{CUT} shown(&one);",
    "a truth value in a union": "one = name(text); one.as.flag = rare; shown(&one);",
    "one of two numbers in a union": "one = name(text); one.as.at.y = n; shown(&one);",
    "a bit-field in a union": "one = name(text); one.as.bits.high = 1; shown(&one);",
    "a long bit-field in a union": "{ union turned t = {text}; t.bits.rest = 1; n += t.text != 0; }",
    "a sum in a union": "one = name(text); one.as.number += n; shown(&one);",
    "one more in a union": "one = name(text); one.as.at.y++; shown(&one);",
    "a number through a pointer": "one = name(text); set(&one.as.number, n); shown(&one);",
    "a number in front of a word": "one = name(text); one.as.number = n; one.as.word = one.as.word; shown(&one);",
    "a value that a call gets": f"{CUT} first(one);",
    "the second value that a call gets": f"{CUT} second(name(text), one);",
    "a value beside a call that passes another": f"{CUT} either(one, first(name(text)));",
    "a value that a call returns": f"{CUT} {{ struct token t; t = given(); first(t); }}",
    "a value that a variable starts with": f"{CUT} {{ struct token t = given(); first(t); }}",
    "a member of a result": f"{CUT} n += given().as.text != 0;",
    "a value that two calls hand on": f"{CUT} first(same(same(one)));",
    "a value that a recursion hands on": f"{CUT} first(chosen(3, one));",
    "a value of a choice": f"{CUT} {{ struct token t = name(text); t = rare ? one : t; first(t); }}",
    "a value behind a comma": f"{CUT} {{ struct token t; t = (n++, one); first(t); }}",
    "a value of a statement expression": f"{CUT} {{ struct token t; t = ({{ struct token k = one; k; }}); first(t); }}",
    "a value assigned twice": f"{CUT} {{ struct token t, u; t = u = one; first(t); }}",
    "a value through a function pointer": f"{CUT} {{ int (*called)(struct token) = first; called(one); }}",
    "a copied record": f"{CUT} {{ struct token t; memcpy(&t, &one, sizeof t); first(t); }}",
    "a moved record": f"{CUT} {{ struct token t[3]; t[0] = t[1] = one; t[2] = name(text); memmove(t + 1, t, 2 * sizeof *t); first(t[2]); }}",
    "a block that grows": f"{CUT} {{ struct token *t = malloc(sizeof *t); if (t) {{ *t = one; struct token *more = realloc(t, 2 * sizeof *t); if (more) first(*more); }} }}",
    "a member copied as a double": f"{CUT} {{ struct token t = name(0); t.as.real = one.as.real; first(t); }}",
    "a member copied as a word": f"{CUT} {{ unsigned long word; memcpy(&word, &one.as, 8); struct token t = name(0); memcpy(&t.as, &word, 8); first(t); }}",
    "a cut record copied by bytes": f"{CUT} {{ struct token t = name(0); copy(&t, &one, sizeof t); first(t); }}",
    "a record swapped by memcpy()": f"{CUT} {{ struct token t = name(0); swap_by_memcpy(&t, &one, sizeof t); first(t); }}",
    "a loop over some bytes": "{ struct entry e = entry; copy(&e, &entry, rare ? 12 : sizeof e); named(&e); }",
    "a cursor over some bytes": "{ struct entry e = entry; copy_back((char *)&e, (const char *)&entry, rare ? 9 : sizeof e); named(&e); }",
    "a loop over some words": "{ struct job j = job; copy_words(&j, &job, rare ? 3 : sizeof j / 4); looked(&j); }",
    "a swap of some bytes": "{ struct entry e = entry; swap(&e, &entry, rare ? sizeof e - 1 : sizeof e); named(&e); }",
    "the other record of a swap": "{ struct entry e = entry; swap(&e, &entry, rare ? sizeof e - 1 : sizeof e); named(&entry); }",
    "zeros up to half of a pointer": "clear(&job, rare ? 12 : 8); looked(&job);",
    "zeros from half of a pointer": "memset((char *)&job + 12, 0, sizeof job - 12); looked(&job);",
    "zeros from bzero()": "bzero(&job, rare ? 12 : 8); looked(&job);",
    "a struct over half of a pointer": "*(struct point *)((char *)&job + 4) = (struct point){n, 1}; looked(&job);",
    "a cut record swapped by bytes": f"{CUT} {{ struct token t = name(0); swap(&one, &t, sizeof t); first(t); }}",
    "a cut word that a variable keeps": f"{CUT} {{ struct token t = name(0); int low = one.as.number, high = one.as.at.y, kept; kept = low; t.as.number = kept; t.as.at.y = high; first(t); }}",
    "a cut word that a wide variable keeps": f"{CUT} {{ struct token t = name(0); double whole = one.as.real; t.as.real = whole; first(t); }}",
    "a cut word that becomes a pointer": f"{CUT} {{ const char *at = (const char *)one.as.word; n += at != 0; }}",
    "halves of two pointers that variables keep": "{ union turned a = {text}, b = {job.id}; int low = a.low, high = b.high; a.low = low; a.high = high; n += a.text != 0; }",
    "half of a pointer that a variable counts": "{ union turned a = {text}; int low = a.low, high = a.high; low++; a.low = low; a.high = high; n += a.text != 0; }",
    "halves of two pointers": "{ const char *other = job.id; memcpy(&job.name, &other, 4); memcpy((char *)&job.name + 4, (char *)&one.as.text + 4, 4); looked(&job); }",
    "strcpy() past its member": "strcpy((char *)&job + 4, rare ? \"abcd\" : \"abc\"); looked(&job);",
    "strncpy() past its member": "strncpy((char *)&job + 4, \"a\", rare ? 5 : 4); looked(&job);",
    "strcat() past its member": "strcpy((char *)&job + 4, \"ab\"); strcat((char *)&job + 4, rare ? \"cd\" : \"c\"); looked(&job);",
    "strncat() past its member": "strcpy((char *)&job + 4, \"ab\"); strncat((char *)&job + 4, \"cdef\", rare ? 2 : 1); looked(&job);",
    "snprintf() past its member": "snprintf((char *)&job + 4, 8, \"%s\", rare ? \"abcd\" : \"abc\"); looked(&job);",
    "sprintf() past its member": "sprintf((char *)&job + 4, \"%d\", rare ? 1234 : 123); looked(&job);",
    "an atomic store": "one = name(text); __atomic_store_n(&one.as.number, n, 5); shown(&one);",
    "an atomic sum": "one = name(text); __sync_fetch_and_add(&one.as.at.y, n); shown(&one);",
    "the result of an overflow built-in": "one = name(text); (void)__builtin_add_overflow(n, 1, &one.as.number); shown(&one);",
    "a pointer that is stepped": "{ union turned t = {text}; t.low = n; t.text++; }",
    "an atomic load": "{ union turned t = {text}; t.low = n; n += __atomic_load_n(&t.text, 5) != 0; }",
}
READS_WHOLE_POINTERS = {
    "a number and then a name": f"{CUT} one.as.text = text; shown(&one);",
    "a number that nothing reads as a name": f"{CUT} value(rare ? number(n) : one.kind == 2 && !rare ? one : number(1));",
    "both numbers of a point": "one = name(text); one.as.at.x = n; one.as.at.y = 1; n = one.as.at.x + one.as.at.y; one.as.word = one.as.word;",
    "the numbers beside a pointer": "job.count = n; job.more++; job.room = 2; set(&job.room, n); job.id[1] = 0; looked(&job);",
    "a record by value beside numbers": "value(joined(number(n), number(1))); value(joined(name(text), number(1))); value(same(name(text)));",
    "a record of a recursion": "one = name(text); value(chosen(3, one)); value(chosen(1, number(n)));",
    "a stack of values": "{ struct token stack[2]; int top = 0; stack[top++] = number(n); stack[--top] = name(text); top++; value(stack[0]); stack[--top].as.number = n; stack[top].kind = 1; value(stack[top]); }",
    "a record copied by bytes": "{ struct entry e; copy(&e, &entry, sizeof e); named(&e); }",
    "a record copied by a cursor": "{ struct entry e; copy_back((char *)&e, (const char *)&entry, sizeof e); named(&e); }",
    "a record copied by words": "{ struct job j; copy_words(&j, &job, sizeof j / 4); looked(&j); }",
    "records swapped by bytes": "{ struct entry e = entry; swap(&e, &entry, sizeof e); named(&e); named(&entry); }",
    "records swapped by memcpy()": "{ struct token t = name(0); one = name(text); swap_by_memcpy(&t, &one, sizeof t); shown(&t); shown(&one); }",
    "a number swapped by memcpy()": "{ struct token t = number(n); one = name(text); swap_by_memcpy(&t, &one, sizeof t); shown(&t); value(one); }",
    "a record copied in two parts": "{ struct job j; memcpy(&j, &job, 12); memcpy((char *)&j + 12, (char *)&job + 12, sizeof j - 12); looked(&j); }",
    "a record cleared by bytes": "clear(&entry, sizeof entry); named(&entry);",
    "a record cleared whole": "memset(&job, 0, sizeof job); bzero(&job, sizeof job); looked(&job);",
    "a counter cleared beside a pointer": "memset(&job.count, 0, sizeof job.count); memset((char *)&job + 20, 0, 4); memset(job.id, 0, 8); looked(&job);",
    "texts in their members": "strcpy(job.id, rare ? \"abc\" : \"\"); strncpy(job.id, \"a\", 4); strcat(job.id, \"b\"); snprintf(job.id, sizeof job.id, \"%d\", n); looked(&job);",
    "both halves of a pointer that variables keep": "{ union turned a = {text}, b; int low = a.low, high = a.high, kept; kept = low; b.low = kept; b.high = high; n += b.text != 0; }",
    "a number whose high half is stored": "one.as.word = 9; one.as.at.y = n; n = (int)one.as.word; one.as.word++;",
    "a pool of slots": "{ union slot slots[2] = {{0}}, *s = &slots[rare]; s->next = slots; strcpy(s->text, \"abc\"); s->text[1] = 0; s->next = slots; n += s->next == slots; }",
    "a block that grows": "{ struct token *t = malloc(sizeof *t); if (t) { *t = name(text); struct token *more = realloc(t, 2 * sizeof *t); if (more) { more[1] = number(n); value(more[0]); value(more[1]); } } }",
    "a pointer behind a number in a table": "{ struct token t[3]; for (int i = 0; i < 3; i++) if (i == 1) t[i] = number(i); else t[i] = name(text); for (int i = 0; i < 3; i++) value(t[i]); }",
    "a member that the library sets": "{ char *behind; strtol(text, &behind, 10); n += behind != 0; job.count = 1; (void)__builtin_add_overflow(n, 1, &job.count); looked(&job); }",
    "a pointer set at once": "{ const char *at; __atomic_store_n(&job.name, text, 5); at = __atomic_load_n(&job.name, 5); n += at != 0; looked(&job); }",
}
NOT_FOLLOWED = {
    "a record in a larger one": "struct { struct token token; int n; } pair = {one, n}; first(pair.token);",
    "a record of a result": "struct pair { struct token token; } pair(void); first(pair().token);",
    "a record behind the parameters": "struct point point = {n, 1}; int any(int, ...); any(1, point);",
    "a function that a call chooses": "int (*pick(void))(struct token); pick()(one);",
    "a record of the next argument": "__builtin_va_list list; struct point point = __builtin_va_arg(list, struct point); n = point.x;",
    "an element of a vector": "int lanes __attribute__((vector_size(8))) = {0}; lanes[n & 1] = 1;",
}


def watched(tmp_path: Path, statements: str, declarations: str = DECLARATIONS) -> WatchedCode:
    read = read_unit(tmp_path, f"{declarations}int main(void) {{ int n = nondet_int(); _Bool rare = nondet_bool(); {statements} return n && rare; }}\n")
    assert isinstance(read.checked, str), read.checked
    return watched_code(read.tree)


def forms_that_read_a_part(tmp_path: Path, forms: dict[str, str]) -> tuple[set[str], list[str]]:
    lines = "".join(f"    if (form == {number}) {{ {statements} }}\n" for number, statements in enumerate(forms.values()))
    claims = "".join(f'    __CPROVER_assert(form != {number} || !leanc_found_a_part, "{name}");\n' for number, name in enumerate(forms))
    begin = "int main(void) { int form = nondet_int(), n = nondet_int(); _Bool rare = nondet_bool(); job.name = text; job.next = &job; entry.name = text; one = name(text); if (n < 0 || n > 9) return 0;"
    read = read_unit(tmp_path, f"{DECLARATIONS}{begin}\n{lines}{claims}    return 0; }}\n")
    assert isinstance(read.checked, str), read.checked
    code = watched_code(read.tree)
    library, parts = own_models(tmp_path, read), tmp_path / "+pointer_parts.i"
    library.write_text(with_noted_stores(library.read_text(encoding="utf-8")), encoding="utf-8")
    found = pointer_parts_model().replace(ASSERTED, "leanc_found_a_part = leanc_found_a_part || !is_whole;")
    parts.write_text(f"_Bool leanc_found_a_part;\n{found}", encoding="utf-8")
    output = cbmc(tmp_path, read.with_watched_pointers(code, read.tells).text, library, parts, checks=LOOPS_OVER_A_RECORD)
    assert output.results, output.errors
    failed = {result["description"] for result in output.results if result["status"] != PROPERTY_HOLDS}
    return failed & forms.keys(), [doubt.shown() for doubt in code.doubts]
