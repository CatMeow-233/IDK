from __future__ import annotations

from enum_operand_support import SOURCE

from leanc.rules.place_types import FUNCTION, UNKNOWN_TYPE

LIBRARY = """void *memcpy(void *, const void *, unsigned long); void *memmove(void *, const void *, unsigned long); void *memset(void *, int, unsigned long); void bzero(void *, unsigned long);
char *strcpy(char *, const char *); char *strncpy(char *, const char *, unsigned long); char *strcat(char *, const char *); char *strncat(char *, const char *, unsigned long);
char *strchr(const char *, int); char *strrchr(const char *, int); int snprintf(char *, unsigned long, const char *, ...); int sprintf(char *, const char *, ...); long time(long *);
long strtol(const char *, char **, int); long long strtoll(const char *, char **, int); unsigned long strtoul(const char *, char **, int); unsigned long long strtoull(const char *, char **, int);
long strtoimax(const char *, char **, int); unsigned long strtoumax(const char *, char **, int); double strtod(const char *, char **); float strtof(const char *, char **); long double strtold(const char *, char **);
long __isoc23_strtol(const char *, char **, int); long long __isoc23_strtoll(const char *, char **, int); unsigned long __isoc23_strtoul(const char *, char **, int);
unsigned long long __isoc23_strtoull(const char *, char **, int); long __isoc23_strtoimax(const char *, char **, int); unsigned long __isoc23_strtoumax(const char *, char **, int);
void *malloc(unsigned long); void *calloc(unsigned long, unsigned long); void *realloc(void *, unsigned long); void free(void *); unsigned long strlen(const char *);
char *strstr(const char *, const char *); void *memchr(const void *, int, unsigned long);
"""
DECLARATIONS = f"""# 1 "{SOURCE}"
typedef unsigned size; unsigned long nondet_ulong(void); int nondet_int(void); _Bool nondet_bool(void); void __CPROVER_assume(_Bool); _Bool __CPROVER_same_object(const void *, const void *);
long __CPROVER_POINTER_OFFSET(const void *); int *__errno_location(void); {LIBRARY}"""
RECORDS = """enum hue { RED, BLUE, SIX = 6 }; struct two { size a, b; }; struct part { size low, high; }; struct pair { short a, b; }; struct bits { size low : 4, high : 28; };
struct cell { struct part part; size level; char name[4]; struct cell *next; char tail[4]; size words[2]; struct cell *behind_words; size grid[2][2]; struct pair pairs[2]; struct bits fields[2];
    struct cell *behind_fields; union { char text[4]; size number; } either; char *ends[1]; size count, more; long whens[1]; size many, some; _Bool flags[1]; char mark, seal; short few; struct cell *behind_flags;
    size lanes __attribute__((vector_size(8))); struct cell *behind_lanes; _Complex float waves[1]; struct cell *behind_waves; _Atomic size counts[2]; struct cell *last; long when; float share; enum hue hue; };
struct table { size count, more; struct { struct cell *link; } rows[2]; }; struct slot { size kind, more; union { struct cell *link; void *any; } as; };
struct longer { struct part part; struct cell *link; size low, high; }; struct other { struct cell *link; size low, high, a, b; }; struct front { struct cell *first; size low, high; }; struct view { size *at; };
struct span { char *at; size left; }; union tail { char *at; unsigned long number; }; struct linked { struct cell *first, *second; size low, high; struct cell *last; };
struct bits_first { size a; size : 3; struct part *at; };
union kept { struct cell *cell; unsigned long number; }; union shown { struct cell *cell; struct two *two; }; union halves { struct cell *cell; size half[2]; }; union shared { struct cell *cell; double share; };
static struct cell end, one;
"""
HELPERS = """extern struct part *foreign; static char zeros[4]; static struct part alone = {1, 2}; static void *spare; static size *seen; static void put(size *at, int i) { at[i] = 0; } static void wipe(void *place, unsigned long length) { memset(place, 0, length); }
static size *same(size *at) { return at; } static void give(void **to, void *from) { *to = from; } static struct view view_of(size *at) { struct view view = {at}; return view; } static unsigned long passed(unsigned long n) { return n; }
static void *again(void) { static void *block; if (!block) block = malloc(sizeof(struct longer)); return block; }
static int cells(const struct cell *cell) { int count = 0; for (; cell; cell = cell->next) count++; return count; }
static struct cell *copied(const struct cell *cell) { struct cell *copy = malloc(sizeof *copy); if (copy) *copy = *cell; return copy; }
static struct cell *cleared(unsigned long n) { struct part *part = (struct part *)copied(&one); if (part) memset(part, 0, n); return (struct cell *)part; }
static struct cell *wiped(unsigned long n) { void *bytes = copied(&one); if (bytes) memset(bytes, 0, n); return bytes; }
static void *twin(const void *from, unsigned long n) { void *to = malloc(n); if (to) memcpy(to, from, n); return to; }
static struct cell *twin_cleared(unsigned long n) { struct part *part = twin(&one, sizeof one); if (part) memset(part, 0, n); return (struct cell *)part; }
static struct longer *shelf; static void *shelved(void) { struct longer *made = malloc(sizeof *made); shelf = made; return made; } 
static struct cell **start_of(struct cell *(*row)[4]) { return *row; } static int framed(void) { struct frame { int depth; } frame = {1}; return frame.depth; }
static char *found(const char *text, int c) { (void)text; (void)c; return one.name; }
static struct two *hidden(struct cell *cell) { struct front *front = malloc(sizeof *front); if (front) front->first = cell; return (struct two *)front; }
static struct front *shown_again(struct cell *cell, _Bool rare) { struct two *two = hidden(cell); if (two) two->b *= !rare; return (struct front *)two; }
static struct part *private_part; static void keep_part(struct cell *cell) { extern struct part *private_part; private_part = (struct part *)cell; }
static struct part *later_part; static void keep_later(struct cell *cell) { later_part = (struct part *)cell; } extern struct part *later_part;
static void wipe_part(struct part *part, _Bool rare) { memset(part, 0, rare ? 12 : 8); } static void wipe_later(_Bool rare) { memset(later_part, 0, rare ? 12 : 8); }
static void with_a_part(void (*use)(struct part *, _Bool), struct part *part, _Bool rare) { use(part, rare); } struct part *nondet_part(void); struct cell nondet_cell(void);
struct hold { struct part *part; size n; }; typedef union { size *at; struct cell *cell; } either_way __attribute__((transparent_union)); static void put_any(either_way to, int i) { to.at[i] = 0; }
"""
ROOM = "(rare ? 6 : 0)"
HELD_PLACES = {
    "an index": f"one.name[{ROOM}] = 0;",
    "an index in front": f"({ROOM})[one.name] = 0;",
    "parentheses": f"(__extension__ (one.name))[{ROOM}] = 0;",
    "a star": f"*(one.name + {ROOM}) = 0;",
    "a star and an address": f"*&one.name[{ROOM}] = 0;",
    "steps": "{ char *at = one.name; if (rare) { ++at; at++; at += 4; } *at = 0; }",
    "steps back": "{ char *at = &one.name[3]; if (rare) { at--; --at; at -= -5; } *at = 0; }",
    "a choice": "(rare ? one.name + 6 : one.name)[0] = 0;",
    "a choice without a middle": f"(one.name ?: 0)[{ROOM}] = 0;",
    "a list of expressions": f"(form++, one.name)[{ROOM}] = 0;",
    "an assignment as a value": f"{{ char *at; (at = one.name)[{ROOM}] = 0; }}",
    "a statement expression": f"({{ char *at = one.name; at; }})[{ROOM}] = 0;",
    "a generic selection": f"_Generic(0, int: one.name)[{ROOM}] = 0;",
    "a chosen expression": f"__builtin_choose_expr(1, one, one).name[{ROOM}] = 0;",
    "a cast": f"((unsigned char *)(void *)one.name)[{ROOM}] = 0;",
    "a pointer to const": f"{{ const char *const at = one.name; ((char *)at)[{ROOM}] = 0; }}",
    "a row": "one.grid[rare ? 2 : 0][0] = 0;",
    "an element of a row": "one.grid[1][rare ? 2 : 0] = 0;",
    "a pointer to an array": f"{{ char (*at)[4] = &one.name; (*at)[{ROOM}] = 0; }}",
    "a pointer to an array that moves": "{ char (*at)[4] = &one.name; at[rare][2] = 0; }",
    "a record in an array": "one.pairs[rare ? 4 : 0].a = 0;",
    "a pointer to a record": "{ struct pair *at = one.pairs; at += rare ? 4 : 0; at->a = 0; }",
    "a record as a whole": "one.pairs[rare ? 4 : 0] = (struct pair){1, 2};",
    "a bit-field": "one.fields[rare ? 2 : 0].low = 0;",
    "a union": f"one.either.text[{ROOM}] = 0;",
    "a vector": "one.lanes[rare ? 2 : 0] = 0;",
    "the real part": "__real__ one.waves[rare ? 1 : 0] = 0;",
    "the imaginary part": "__imag__ one.waves[rare ? 1 : 0] = 0;",
    "an atomic object": "one.counts[rare ? 2 : 0] = 0;",
    "a type written with typeof": f"{{ __typeof__(one.name) *at = &one.name; (*at)[{ROOM}] = 0; }}",
    "a type of the initialiser": f"{{ __auto_type at = &one.name[0]; at[{ROOM}] = 0; }}",
    "a record behind a pointer": f"{{ struct cell *cell = &one; cell->name[{ROOM}] = 0; }}",
}
CHANGES = ("+= 1", "-= 1", "*= 0", "/= 2", "%= 2", "&= 0", "|= 1", "^= 1", "<<= 1", ">>= 1")
HELD_CHANGES = {f"words {change}": f"one.words[rare ? 2 : 0] {change};" for change in CHANGES} | {
    "one more": "one.words[rare ? 2 : 0]++;", "one more before": "++one.words[rare ? 2 : 0];", "one less": "one.words[rare ? 2 : 0]--;", "one less before": "--one.words[rare ? 2 : 0];",
}
NUMBERS = (
    "sizeof(int) + 2", "__builtin_offsetof(struct two, b) + 2", "'\\6'", "(int)6.5f", "(int)(float)(6 + form * 0)", "SIX", "(long)6", "__builtin_types_compatible_p(int, int) * 6", "- -6", "~-7", "!form * 6 + 6", "+6",
    "12 / 2", "20 % 7", "3 << 1", "12 >> 1", "6 & 7", "4 | 2", "5 ^ 3", "(form > -1) * 6", "(form >= 0) * 6", "(form < 99) * 6", "(form <= 99) * 6", "(form == form) * 6", "(form != -1) * 6", "(form && 1) * 6", "(form || 1) * 6",
    "(_Bool)2.5f * 6", "(int)(_Complex float)6", "(int)(_Complex int)6", "(_Bool)(_Complex float)1 * 6", "(_Bool)(_Complex int)1 * 6", "(int)(_Complex int)(_Complex float)6", "(int)(_Complex float)(_Complex int)6",
    "(int)(_Complex double)(_Complex float)6.0f", "(int)(_Complex long)(_Complex int)6", "(int)(6.0f + 0.0fi)", "(_Bool)one.name * 6", "one.level * 0 + 6", "(int)one.counts[0] * 0 + 6", "({ int six = 6; six; })", "(int){6}",
)
HELD_NUMBERS = {f"the number {number}": f"one.name[rare ? {number} : 0] = 0;" for number in NUMBERS}
WRITE = "one.name[rare ? i : 0] = 0;"
HELD_STATEMENTS = {
    "if": f"{{ int i = 6; if (rare) {WRITE} else ; }}",
    "while": f"{{ int i = 0; while (i < 7) {{ {WRITE} i++; }} }}",
    "do": f"{{ int i = 0; do {{ {WRITE} i++; continue; }} while (i < 7); }}",
    "for": f"for (int i = 0; i < 7; i++) {{ {WRITE} if (i > 6) break; }}",
    "switch": f"{{ int i = 6; switch (i) {{ case 5: break; case 6: {WRITE} __attribute__((fallthrough)); default: ; }} }}",
    "goto": f"{{ __label__ over; int i = 6; if (!rare) goto over; {WRITE} over: ; }}",
}
HELD_BY_THE_LIBRARY = {
    "memset": "memset(one.name, 0, rare ? 8 : 4);", "__builtin_memset": "__builtin_memset(one.name, 0, rare ? 8 : 4);", "bzero": "bzero(one.name, rare ? 8 : 4);",
    "memcpy": "memcpy(one.name, zeros, rare ? 8 : 4);", "memmove": "memmove(one.name, zeros, rare ? 8 : 4);", "strcpy": "strcpy(one.name, rare ? \"abcdef\" : \"a\");",
    "strcat": "{ one.name[0] = 0; strcat(one.name, rare ? \"abcdef\" : \"a\"); }", "strncpy": "strncpy(one.name, \"a\", rare ? 8 : 4);",
    "strncat": "{ one.name[0] = 0; strncat(one.name, \"abcdef\", rare ? 6 : 1); }", "sprintf": "sprintf(one.name, \"%s\", rare ? \"abcdef\" : \"a\");",
    "snprintf": "snprintf(one.name, rare ? 8 : 4, \"%s\", rare ? \"abcdef\" : \"a\");", "strchr": f"{{ one.name[0] = 'a'; strchr(one.name, 'a')[{ROOM}] = 0; }}",
    "strrchr": f"{{ one.name[0] = 'a'; one.name[1] = 0; strrchr(one.name, 'a')[{ROOM}] = 0; }}", "time": "time(one.whens + rare);", "strtol": "strtol(\"5\", one.ends + rare, 10);",
    "__atomic_clear": "__atomic_clear(one.flags + rare, 5);", "__atomic_test_and_set": "__atomic_test_and_set(one.flags + rare, 5);",
    "__atomic_exchange": "{ size zero = 0, other = 0; __atomic_exchange(&other, &zero, one.words + (rare ? 2 : 0), 5); }",
    "__sync_fetch_and_and": "__sync_fetch_and_and(one.words + (rare ? 2 : 0), 0);", "a loop of the program": "for (int i = 0; i < (rare ? 8 : 4); i++) one.name[i] = zeros[i];",
}
HELD = {**HELD_PLACES, **HELD_CHANGES, **HELD_NUMBERS, **HELD_STATEMENTS, **HELD_BY_THE_LIBRARY}
FAR = "(rare ? 2 : 0)"
CUT = {
    "a base record that memset() clears": "{ struct part *part = (struct part *)&one; memset(part, 0, rare ? 12 : 8); }",
    "a second record of one name": "{ struct two { size a; } small, *at = &small; at->a = 0; }",
    "a base record that moves": "{ struct part *part = (struct part *)&one; part[rare].low = 0; }",
    "a base record that becomes another one": "{ struct part *part = (struct part *)&one; ((struct longer *)part)->low = 0; }",
    "one block as two records": "{ void *block = malloc(sizeof(struct longer)); struct longer *longer = block; struct other *other = block; if (longer) { longer->link = &end; other->high = 0; one.next = longer->link; } }",
    "a block that a function gives twice": "{ if (!spare) spare = malloc(sizeof(struct longer)); struct longer *longer = spare; struct other *other = spare; if (longer) { longer->link = &end; other->high = 0; one.next = longer->link; } }",
    "a block that a function keeps and gives twice": "{ struct longer *longer = again(); struct other *other = again(); if (longer) { longer->link = &end; other->high = 0; one.next = longer->link; } }",
    "the first part of a block that moves": "{ struct part *part = malloc(sizeof(struct longer)); struct longer *longer = (struct longer *)part; if (part) { longer->link = &end; part[rare].low = 0; one.next = longer->link; } }",
    "a number as a pointer to another type": "{ union kept kept = {&one}; struct two *two = (struct two *)kept.number; two[rare].a = 0; }",
    "a number that is written out": "{ union kept kept = {&one}; kept.number = 0x100000000000ul; kept.cell->part.low = 0; }",
    "a number that is moved": "{ union kept kept = {&one}; kept.number += rare ? 8 : 0; kept.cell->part.low = 0; }",
    "a number that is moved by half of a pointer": "{ struct cell *links[2] = {&end, &end}; union { struct cell **at; unsigned long number; } kept = {links}; kept.number += rare ? 4 : 0; *kept.at = 0;"
    " one.next = links[1]; }",
    "a number that a function moves": "{ union kept kept = {&one}; unsigned long number = passed(kept.number + 8 * rare); kept.number = number; kept.cell->part.low = 0; }",
    "a number that memcpy() moves": "{ struct cell *cell = &one; unsigned long number; memcpy(&number, &cell, 8); number |= rare; memcpy(&cell, &number, 8); cell->part.low = 0; }",
    "one member by a longer length": "memset(&one.level, 0, 5);",
    "one member by the size of a longer type": "memset(&one.level, 0, sizeof(long));",
    "half of a number by its length": "{ union kept kept = {&end}; unsigned long number = kept.number; if (rare) memset(&number, 0, 4); kept.number = number; one.next = kept.cell; }",
    "half of a number": "{ union kept kept = {&end}; union { unsigned long all; size half[2]; } number = {kept.number}; number.half[0] = 0; kept.number = number.all; one.next = kept.cell; }",
    "a number that was an int for a while": "{ union kept kept = {&end}; size low = (size)kept.number; kept.number = low; one.next = kept.cell; }",
    "bytes of a number": "{ union kept kept = {&end}; unsigned long number = kept.number; ((char *)&number)[rare] = 0; kept.number = number; one.next = kept.cell; }",
    "a number kept in a double": "{ union shared shared = {&end}; shared.share = shared.share * 0.5; one.next = shared.cell; }",
    "half of a pointer in a union": "{ union halves halves = {&end}; halves.half[0] *= !rare; one.next = halves.cell; }",
    "a pointer to two types in a union": "{ union shown shown = {&one}; shown.two->b = 0; }",
    "a link and more as bytes": "{ struct front front = {&end, 1, 2}; struct cell *links[2] = {&end, &end}; memcpy(&front.first, links, sizeof links); front.low = 0; one.next = front.first; }",
    "a table that ends in a record": "{ struct table table = {1, 2, {{&end}, {0}}}; memset(&table, 0, rare ? 12 : 8); one.next = table.rows[0].link; }",
    "a table cleared by a number of bytes": "{ struct table table = {1, 2, {{&end}, {0}}}; if (rare) memset(&table, 0, 12); one.next = table.rows[0].link; }",
    "a record without a name": "{ struct { size low, high; struct cell *link; } plain = {1, 2, &end}; memset(&plain, 0, rare ? 12 : 8); one.next = plain.link; }",
    "half of a pointer as a bit-field": "{ union { struct cell *cell; unsigned long low : 32; } half = {&end}; if (rare) half.low = 0; one.next = half.cell; }",
    "half of a pointer through the address of a union": "{ union { size half[2]; struct cell *cell; } turned = {.cell = &end}; size *at = (size *)&turned; if (rare) *at = 0; one.next = turned.cell; }",
    "the first pointer of a record through its address": f"{{ struct view view = {{&one.level}}; size **at = (size **)&view; (*at)[{FAR}] = 0; }}",
    "a copy that ends in a record": "{ struct table table = {1, 2, {{&end}, {0}}}, none = {0}; memcpy(&table, &none, rare ? 12 : 8); one.next = table.rows[0].link; }",
    "a copy of another record": "{ struct front front = {&end, 1, 2}; struct longer longer = {{1, 2}, &end, 3, 4}; memcpy(&longer, &front, sizeof front); one.next = longer.link; }",
    "a record that another function names as well": "{ struct frame { struct cell *first; size low, high; } frame = {&end, 1, 2}; one.level = framed(); memset(&frame, 0, rare ? 4 : 16); one.next = frame.first; }",
    "a record that ends in a union": "{ struct slot slot = {1, 2, {&end}}; memset(&slot, 0, rare ? 12 : 8); one.next = slot.as.link; }",
    "a link that moves over two numbers": "{ struct front front = {&end, 1, 2}; struct cell **at = &front.first; at[1] = &end; front.low = 0; one.next = at[rare]; }",
    "links copied from two numbers": "{ struct front front = {&end, 0, 0}; struct cell *links[2]; memcpy(links, &front.first, 16); one.next = links[rare]; }",
    "bytes and back": "{ struct cell *cell = (struct cell *)((char *)&one + (rare ? 8 : 0)); cell->part.low = 0; }",
    "bytes behind a text that starts a record": "{ struct label { char name[8]; struct cell *link; } label = {\"a\", &end}; ((char *)&label)[rare ? 8 : 0] = 0; one.next = label.link; }",
    "a text behind a text that starts a record": "{ struct label { char name[8]; struct cell *link; } label = {\"a\", &end}; strcpy((char *)&label + 6, rare ? \"ab\" : \"a\"); one.next = label.link; }",
    "void and back": "{ struct cell *cell = (void *)&one + (rare ? 8 : 0); cell->part.low = 0; }",
    "a member that a function moves": f"put(&one.level, {FAR});",
    "a member that a function gives back": f"same(&one.level)[{FAR}] = 0;",
    "a member in a record": f"view_of(&one.level).at[{FAR}] = 0;",
    "a member in a compound literal": f"{{ struct view *view = &(struct view){{&one.level}}; view->at[{FAR}] = 0; }}",
    "a member in a second record of one name": f"{{ struct view {{ size *at; size more; }} view = {{&one.level}}, other; other.at = one.words; view.at[{FAR}] = 0; }}",
    "an array that a number keeps": "{ union { size *from; unsigned long number; } first = {one.words}; union { size *to; unsigned long number; } second; second.number = first.number;"
    f" second.to[{FAR}] = 0; }}",
    "an array that a number keeps for memset()": "{ union { size *from; unsigned long number; } first = {one.words}; union { size *to; unsigned long number; } second; second.number = first.number;"
    " memset(second.to, 0, rare ? 16 : 8); }",
    "an array that a number keeps for a variable": "{ union { size *from; unsigned long number; } first = {one.words}, second; second.number = first.number;"
    f" size *at = second.from; at[{FAR}] = 0; }}",
    "an array that a number keeps behind a pointer": "{ union { size *from; unsigned long number; } first = {one.words}, second; size **at = &second.from; second.number = first.number;"
    f" (*at)[{FAR}] = 0; }}",
    "an array that a number keeps for a union": "{ size *from = one.words; unsigned long number; union { size *to, *same; } kept; memcpy(&number, &from, 8); memcpy(&kept.to, &number, 8);"
    f" kept.same[{FAR}] = 0; }}",
    "a member in a table": f"{{ size *table[1] = {{&one.level}}; table[0][{FAR}] = 0; }}",
    "a member that a variable keeps": f"{{ seen = &one.level; seen[{FAR}] = 0; }}",
    "a member through a pointer to void": f"{{ void *at; give(&at, &one.level); ((size *)at)[{FAR}] = 0; }}",
    "a member behind a pointer to a pointer to void": f"{{ size *at; give((void **)&at, &one.level); at[{FAR}] = 0; }}",
    "an element that an overflow built-in writes": f"__builtin_add_overflow(0u, 0u, one.words + {FAR});",
    "a member behind a function pointer": f"{{ void (*called)(size *, int) = put; called(&one.level, {FAR}); }}",
    "a member that moves in a loop": "{ size *at = &one.level; for (int i = 0; i < (rare ? 2 : 0); i++) at++; *at = 0; }",
    "a member that an assumption writes": f"__CPROVER_assume((*(&one.level + {FAR}) = 0, 1));",
    "a member that an atomic store in an assumption writes": f"__CPROVER_assume((__atomic_store_n(&one.level + {FAR}, 0, 5), 1));",
    "a generic selection of a pointer": f"{{ char *at = _Generic(0, int: one.name); at[{ROOM}] = 0; }}",
    "a row of another length": f"{{ size (*row)[4] = (size (*)[4])one.words; (*row)[{FAR}] = 0; }}",
    "a pointer in an atomic object": f"{{ size *_Atomic at = &one.level; at[{FAR}] = 0; }}",
    "a pointer that an atomic built-in stores": f"{{ size *at = 0; __atomic_store_n(&at, &one.level, 5); at[{FAR}] = 0; }}",
    "a character found behind a member": "{ char *found = strchr(&one.mark, 'a'); if (found) *found = 0; }",
    "strcpy() as a value": "{ char *(*copy)(char *, const char *) = strcpy; copy(&one.mark, rare ? \"abcdef\" : \"\"); }",
    "a function without a model": "{ void swab(const void *, void *, long); swab(&end, &one.level, rare ? 12 : 4); }",
    "a part of a block that another function made": "{ struct cell *copy = cleared(rare ? 12 : 8); if (copy) one.next = copy->next; }",
    "bytes of a block that another function made": "{ struct cell *copy = wiped(rare ? 12 : 8); if (copy) one.next = copy->next; }",
    "a part of a block that another function copied": "{ struct cell *copy = twin_cleared(rare ? 12 : 8); if (copy) one.next = copy->next; }",
    "a block that three functions see": "{ struct front *front = shown_again(&end, rare); if (front) one.next = front->first; }",
    "a block that its maker keeps as well": "{ struct other *other = shelved(); if (other) { shelf->link = &end; other->low *= !rare; one.next = shelf->link; } }",
    "a block of pointers to two types": "{ void *block = malloc(8); struct part **parts = block; struct cell **cells = block; if (block) { *parts = &alone; wipe_part(*parts, 0); *cells = &one; wipe_part(*parts, rare); } }",
    "a function that only a record names": "{ struct { void (*use)(struct part *, _Bool); int n; } named = {wipe_part, 1}, copy = named; copy.use((struct part *)&one, rare); }",
    "a private variable that a block declares again": "{ private_part = &alone; keep_part(&one); memset(private_part, 0, rare ? 12 : 8); }",
    "a private variable that the file declares again": "{ later_part = &alone; keep_later(&one); wipe_later(rare); }",
    "a pointer that __sync_val_compare_and_swap() gives": "{ static struct part *part; part = (struct part *)&one; struct part *again = __sync_val_compare_and_swap(&part, 0, 0); wipe_part(again, rare); }",
    "a pointer that __sync_lock_test_and_set() gives": "{ static struct part *part; part = (struct part *)&one; struct part *again = __sync_lock_test_and_set(&part, 0); wipe_part(again, rare); }",
    "a pointer that the harness leaves open": "{ struct part *part = nondet_part(); __CPROVER_assume(part == (struct part *)&one); wipe_part(part, rare); }",
    "a pointer that the harness leaves open beside its object": "{ struct part *part = nondet_part(); __CPROVER_assume(__CPROVER_same_object(part, &one) && __CPROVER_POINTER_OFFSET(part) == 0); wipe_part(part, rare); }",
    "a pointer without a value beside null": "{ struct part *part; __CPROVER_assume(part != 0 && __CPROVER_same_object(part, &one) && __CPROVER_POINTER_OFFSET(part) == 0); wipe_part(part, rare); }",
    "a pointer without a value": "{ struct part *part; __CPROVER_assume(part == (struct part *)&one); wipe_part(part, rare); }",
    "a pointer without a value on one path": "{ struct part *part; if (form > 9) part = &end.part; __CPROVER_assume(form > 9 || (struct part *)&one == part); wipe_part(part, rare); }",
    "a member that the harness leaves open": "{ struct cell cell = nondet_cell(); __CPROVER_assume(cell.next == (struct cell *)&one.tail); cell.next->part.low = 0; }",
    "a member of a block without a value": "{ struct hold *hold = malloc(sizeof *hold), other = {&end.part, 1}; if (hold) { __CPROVER_assume(hold->part == (struct part *)&one); wipe_part(hold->part, rare); wipe_part(other.part, 0); } }",
    "a member without a value beside a cleared block": "{ struct two *two = calloc(1, sizeof *two); struct hold *hold = malloc(sizeof *hold); if (two && hold) wipe_part(hold->part, rare); }",
    "a pointer without a value beside cleared bytes": "{ wipe(zeros, 4); struct part *part; if (part) wipe_part(part, rare); }",
    "a member without a value beside a cleared text": "{ memset(one.name, 0, 4); struct hold *hold = malloc(sizeof *hold); if (hold) wipe_part(hold->part, rare); }",
    "two pointers that only give each other": "{ struct part *first, *second; if (form) first = second; else second = first; if (first) wipe_part(first, rare); }",
    "a variable that no file defines": "{ if (foreign) wipe_part(foreign, rare); }",
    "a pointer that nothing gives a value": "{ struct part *part; if (part) wipe_part(part, rare); }",
    "a part behind a function pointer": "{ void (*const use[1])(struct part *, _Bool) = {wipe_part}; with_a_part(use[0], (struct part *)&one, rare); }",
    "a function pointer that nothing gives a value": "{ void (*use)(struct part *, _Bool); if (use) { void (*const other)(struct part *, _Bool) = wipe_part; other(&alone, 0); use((struct part *)&one, rare); } }",
    "an argument of several types": f"put_any(&one.level, {FAR});",
    "the end of a number in a record": "{ struct span span = {0, 0}; strtol(one.name, (char **)&span, 10); span.at[rare ? 8 : 0] = 0; }",
    "the end of a number in a union": "{ union tail tail; strtol(one.name, (char **)&tail, 10); tail.at[rare ? 8 : 0] = 0; }",
    "the end of a number behind one member": "{ char *behind; strtol(&one.mark, &behind, 10); *behind = 0; }",
    "a text over a record": "strcpy((char *)&one, rare ? \"abcdefghijkl\" : \"\");",
    "a number in a vector": "{ union kept kept = {&one}; unsigned long plain = kept.number, *at = &plain; (void)at; unsigned long lanes __attribute__((vector_size(16))) = {kept.number, 0}, more __attribute__((vector_size(16))) = {8 * rare, 0}; lanes += more;"
    " kept.number = lanes[0]; kept.cell->part.low = 0; }",
    "a vector as a number": "{ union kept kept = {&one}; size lanes __attribute__((vector_size(8))) = (size __attribute__((vector_size(8))))kept.number; lanes[0] += rare ? 8 : 0; kept.number = (unsigned long)lanes;"
    " kept.cell->part.low = 0; }",
    "a bit-field beside a number": "{ union kept kept = {&end}; union { unsigned long number; unsigned long low : 32; } split = {kept.number}; split.low *= !rare; kept.number = split.number; one.next = kept.cell; }",
    "a number in a bit-field": "{ union kept kept = {&end}; struct { unsigned long low : 60, high : 4; } bits = {kept.number, 0}; kept.number = bits.low; one.next = kept.cell; }",
    "two unnamed views of one place": "{ union { struct { struct cell *cell; }; struct { unsigned long number; }; } view = {{&one}}; view.number += 8 * rare; view.cell->part.low = 0; }",
    "a number in a packed record": "{ union kept kept = {&end}; struct __attribute__((packed)) { size mark; unsigned long number; size more; } note = {1, kept.number, 2}; memset(&note, 0, 8 * rare); kept.number = note.number; one.next = kept.cell; }",
    "a number in a type of a smaller alignment": "{ typedef unsigned long loose __attribute__((aligned(4))); union kept kept = {&end}; struct { size mark; loose number; } note = {1, kept.number}; memset(&note, 0, 8 * rare);"
    " kept.number = note.number; one.next = kept.cell; }",
    "links with an attribute": "{ typedef struct cell *link; struct { size low, high; struct { link __attribute__((btf_type_tag(\"own\"))) links[2]; } in; } tagged = {1, 2, {{&end}}}; memset(&tagged, 0, rare ? 12 : 8);"
    " one.next = tagged.in.links[0]; }",
    "a row over one link": "{ struct front front = {0, 1, 2}; struct cell *(*pair)[2] = (struct cell *(*)[2])&front.first; (*pair)[1] = &end; front.low *= !rare; one.next = (*pair)[1]; }",
    "a longer row of links": "{ struct { struct cell *links[2]; size low, high; } table = {{0}, 1, 2}; struct cell *(*row)[4] = (struct cell *(*)[4])table.links; (*row)[2] = &end; table.low *= !rare; one.next = (*row)[2]; }",
    "a longer row that a function gives": "{ struct { struct cell *links[2]; size low, high; } table = {{0}, 1, 2}; struct cell **at = start_of((struct cell *(*)[4])table.links); at[2] = &end; table.low *= !rare; one.next = at[2]; }",
    "a member behind an unnamed bit-field": "{ struct bits_first first = {1, (struct part *)&one}, other; other.at = &alone; wipe_part(first.at, rare); }",
    "strchr() beside a function of the program": f"{{ char *(*const find[2])(const char *, int) = {{strchr, found}}; char *at = find[form & 1](&one.mark, 0); if (at) at[{FAR}] = 0; }}",
    "strchr() as a value": f"{{ char *(*const find)(const char *, int) = strchr; char *at = find(&one.mark, 0); if (at) at[{FAR}] = 0; }}",
    "a moved block of another type": "{ struct longer *longer = malloc(sizeof *longer); if (longer) { longer->link = &end; struct other *other = realloc(longer, sizeof *other); if (other) { other->high *= !rare;"
    " longer = realloc(other, sizeof *longer); if (longer) one.next = longer->link; } } }",
    "realloc() as a value": "{ void *(*const again)(void *, unsigned long) = realloc; struct longer *longer = malloc(sizeof *longer); if (longer) { longer->link = &end; struct other *other = again(longer, sizeof *other);"
    " if (other) { other->high *= !rare; longer = again(other, sizeof *longer); if (longer) one.next = longer->link; } } }",
    "a cast to a union": "{ union shown shown = (union shown)&one; shown.two->b = 0; }",
    "a record from the arguments": "{ __builtin_va_list list; struct front front = {&end, 1, 2}; if (rare) front = __builtin_va_arg(list, struct front); one.next = front.first; }",
}
UNSEEN = {
    "a member": f"{{ struct view view = {{one.words}}; view.at[{FAR}] = 0; }}",
    "a table": f"{{ size *kept[2] = {{one.words}}; kept[0][{FAR}] = 0; }}",
    "a block": f"{{ size **kept = malloc(sizeof *kept); if (kept) {{ *kept = one.words; (*kept)[{FAR}] = 0; }} }}",
    "a variable that lasts": f"{{ static size *kept; kept = one.words; kept[{FAR}] = 0; }}",
    "a pointer to a pointer": f"{{ size *kept; *(void **)&kept = one.words; kept[{FAR}] = 0; }}",
    "a copy of a pointer": f"{{ size *first = one.words, *kept; memcpy(&kept, &first, sizeof kept); kept[{FAR}] = 0; }}",
    "a copy of a record": f"{{ struct view first = {{one.words}}, kept = first; kept.at[{FAR}] = 0; }}",
}
AT_A_MEMBER = f"&one.level + {FAR}"
MEMBERS_BY_SIZE = {1: "mark", 2: "few", 4: "level", 8: "when"}
OPERATIONS = ("add", "sub", "and", "or", "xor", "nand")
LOCKED = {**{f"fetch_and_{name}": ", 0" for name in OPERATIONS}, **{f"{name}_and_fetch": ", 0" for name in OPERATIONS}} | {
    "lock_test_and_set": ", 0", "bool_compare_and_swap": ", 1, 0", "val_compare_and_swap": ", 1, 0", "lock_release": "",
}
STORES_ONE = {
    **{f"__sync_{name}_{size}": f"__sync_{name}(&one.{member} + {FAR}{values});" for name, values in LOCKED.items() for size, member in MEMBERS_BY_SIZE.items()},
    **{f"__atomic_{name}": f"__atomic_{name}({AT_A_MEMBER}, 0, 5);" for operation in OPERATIONS for name in (f"fetch_{operation}", f"{operation}_fetch")},
    **{f"__atomic_{name}": f"__atomic_{name}({AT_A_MEMBER}, 0, 5);" for name in ("store_n", "exchange_n")},
    "__atomic_load_n": f"one.level = __atomic_load_n({AT_A_MEMBER}, 5);",
    "__atomic_load": f"{{ size zero = 0; __atomic_load(&zero, {AT_A_MEMBER}, 5); }}",
    "__atomic_store": f"{{ size zero = 0; __atomic_store({AT_A_MEMBER}, &zero, 5); }}",
    "__atomic_exchange": f"{{ size zero = 0, other = 0; __atomic_exchange(&zero, &other, {AT_A_MEMBER}, 5); }}",
    "__atomic_compare_exchange": f"{{ size zero = 0, other = 1; __atomic_compare_exchange(&zero, {AT_A_MEMBER}, &other, 0, 5, 5); }}",
    "__atomic_compare_exchange_n": f"{{ size zero = 0; __atomic_compare_exchange_n(&zero, {AT_A_MEMBER}, 1, 0, 5, 5); }}",
    "__atomic_clear": f"__atomic_clear((_Bool *)&one.mark + {FAR}, 5);",
    "__atomic_test_and_set": f"__atomic_test_and_set(&one.mark + {FAR}, 5);",
    "time": "time(&one.when - 1);",
}
OVERFLOWS = {
    f"__builtin_{sign}{name}{size}_overflow": f"__builtin_{sign}{name}{size}_overflow(0, 0, ({'' if sign else 'unsigned '}{kind.removeprefix('unsigned ')} *)({AT_A_MEMBER}));"
    for name in ("add", "sub", "mul") for sign in ("", "s", "u") for size, kind in {"": "int", "l": "long", "ll": "long long"}.items()
    if sign or not size
}
ENDS = {
    f"{prefix}{name}": f"{prefix}{name}(one.tail, &one.next + {FAR}{', 10' * (not name.endswith(('d', 'f')))});"
    for prefix, names in (("", ("strtol", "strtoll", "strtoul", "strtoull", "strtoimax", "strtoumax", "strtod", "strtof", "strtold")), ("__isoc23_", ("strtol", "strtoll", "strtoul", "strtoull", "strtoimax", "strtoumax")))
    for name in names
}
WRITTEN_BYTES = {
    **{name: f"{name}(&one.level, 0, rare ? 12 : 4);" for name in ("memset", "__builtin_memset")}, "bzero": "bzero(&one.level, rare ? 12 : 4);",
    **{name: f"{name}(&one.level, &end, rare ? 12 : 4);" for name in ("memcpy", "memmove")}, **{name: f"{name}(&one.mark, one.tail);" for name in ("strcpy", "strcat")},
    **{name: f"{name}(&one.mark, one.tail, 4);" for name in ("strncpy", "strncat")}, "sprintf": "sprintf(&one.mark, \"%d\", one.level);", "snprintf": "snprintf(&one.mark, 8, \"%d\", one.level);",
    **{name: f"{name}(&one.mark, 'a')[{FAR}] = 0;" for name in ("strchr", "strrchr")},
}
BY_NAME = {**STORES_ONE, **OVERFLOWS, **ENDS, **WRITTEN_BYTES}
KNOWN = {
    "a base record in its place": "{ struct part *part = (struct part *)&one; part->low = 0; set(&part->high); }",
    "a block for each record": "{ struct cell *cell = made(sizeof *cell); struct front *front = made(sizeof *front); if (cell && front) { cell->next = &end; front->first = cell; front->low = 0; free(front); free(cell); } }",
    "a block that is cleared": "{ struct cell *cells = calloc(2, sizeof *cells); if (cells) { cells[1].next = &end; memset(cells, 0, 2 * sizeof *cells); cells = realloc(cells, 3 * sizeof *cells); free(cells); } }",
    "a pointer to a pointer": "{ struct cell **link = &one.next; while (*link) link = &(*link)->next; *link = &end; struct cell *links[2] = {0}; for (int i = 0; i < 2; i++) links[i] = &one; }",
    "a table on the heap": "{ struct cell **slots = calloc(2, sizeof *slots); struct cell **link = &one.next; if (slots) { slots[form & 1] = *link; *link = 0; memset(slots, 0, 2 * sizeof *slots); free(slots); } }",
    "a number that is only copied": "{ union kept kept = {&one}, other; other.number = kept.number; other.cell->level = 1; unsigned long number = other.number; kept.number = number; kept.cell->level = 2; }",
    "a number that memcpy() copies": "{ struct cell *cell = &one; unsigned long number; memcpy(&number, &cell, sizeof number); memcpy(&cell, &number, 8); cell->level = 1; }",
    "allocators behind pointers": "{ void *(*get)(unsigned long) = malloc; void (*drop)(void *) = free; struct cell *cell = get(sizeof *cell); if (cell) { cell->next = &end; drop(cell); } }",
    "a pointer to void for one type": "{ void *at; give(&at, &one); ((struct cell *)at)->level = 1; }",
    "a buffer read as words": "{ static size buffer[4]; size *at = buffer; at += 3; *at = 1; memset(buffer, 0, sizeof buffer); }",
    "a member array behind void": "{ wipe(one.words, rare ? 8 : 4); size *at = one.words; at[1] = 0; }",
    "a text in a member": "{ char *text = one.name, *behind; while (*text) *text++ = 0; snprintf(one.name, sizeof one.name, \"%d\", form); strtol(one.name, &behind, 10); *behind = 0; }",
    "an end that a member keeps": "strtol(\"5\", &one.ends[0], 10);",
    "one member as bytes": "{ struct cell *cell = &end; memset(&one.next, 0, sizeof one.next); memcpy(&one.last, &cell, sizeof cell); memcpy(&one.part, &end.part, sizeof one.part); }",
    "one member by a length in numbers": "{ memset(&one.level, 0, 4); memcpy(&one.level, \"ab\", 2); memset(&one.level, 0, sizeof(int)); memset(&one.mark, 0, (1)); memset(&one.level, 0, sizeof(_Bool)); }",
    "a sum in a member": "{ size sum; __builtin_add_overflow(one.level, 1u, &sum); one.level = sum; }",
    "the first element behind a member": "{ size *at = &one.level; at[0] = 1; }",
    "numbers of another type": "{ static float shares[4]; size *at = (size *)shares; at += 2; *at = 0; one.level = at[1]; }",
    "rows laid over a table": "{ struct cell *flat[4] = {0}; struct cell *(*rows)[2] = (struct cell *(*)[2])flat; rows[1][0] = &one; one.next = rows[1][0]; }",
    "commands and tests behind pointers": "{ static int (*const commands[])(struct front *, int) = {first_low, first_high}; struct front front = {&one, 1, 2}; one.level = commands[form & 1](&front, 1); one.level += any_cell(is_level, &one, 2); }",
    "a union whose link nothing uses": "{ union { struct cell *cell; size number; } value = {0}; value.number = 1; one.level = value.number; }",
    "a list of a file that nothing fills": "{ static struct cell *spare; if (spare) spare->level = 1; }",
    "a table of a block that nothing fills": "{ struct cell **slots = calloc(2, sizeof *slots); if (slots) for (struct cell *cell = slots[form & 1]; cell; cell = cell->next) cell->level = 1; }",
    "a member of a variable that nothing fills": "{ static struct cell nodes[2]; struct cell *cell = nodes[form & 1].behind_words; if (cell) cell->level = 1; }",
    "a member of a record of a function that nothing fills": "{ one.level = empty_of(); }",
    "a member that memset() clears": "{ struct slot slot; memset(&slot, 0, sizeof slot); if (slot.as.link) slot.as.link->level = 1; }",
    "a member of a block that a function clears": "{ struct longer *longer = made(sizeof *longer); if (longer && longer->link) longer->link->level = 1; }",
    "a member of a block that calloc() gives a function": "{ struct longer *longer = zeroed(sizeof *longer); if (longer) { struct cell *cell = longer->link; if (cell) set(&cell->level); } }",
    "a command that nothing runs": "{ static const struct { int (*set)(struct front *, int), (*reset)(struct front *, int); } calls = {first_low, first_high}; struct front front = {0}; one.level = calls.set(&front, 1); }",
    "a block of numbers seen as bytes": "{ size *words = malloc(8); unsigned char *bytes = (unsigned char *)words; if (words) { words[1] = 1; bytes[0] = 2; } }",
    "blocks that are kept to be freed": "{ struct cell *cell = noted(sizeof *cell); struct front *front = noted(sizeof *front); if (cell && front) { cell->next = &end; front->first = cell; } free_all(); }",
    "an allocator that a member names": "{ struct space space = {made}; struct cell *cell = space.get(sizeof *cell); struct front *front = space.get(sizeof *front); if (cell && front) { cell->next = &end; front->first = cell; } }",
    "a block that a helper looks at": "{ struct cell *cell = looked_at(sizeof *cell); struct front *front = looked_at(sizeof *front); if (cell && front) { cell->next = &end; front->first = cell; } }",
    "a block of two kinds": "{ struct shape *shape = form ? circle() : square(); if (shape) { shape->next = 0; one.level = shape->kind; free(shape); } }",
    "a record of its own in each of two functions": "{ one.level = depth_of(&one) + size_of(&one); }",
    "a type of its own in each of two functions": "{ one.level = first_of(&one) + last_of(&one); }",
    "an argument of several types": "{ set_any(&one.level); set_any(&one); }",
    "a character of a text": "{ char *at = strstr(one.name, \"a\"), *other = memchr(one.name, 'a', sizeof one.name); if (at) *at = 0; if (other) *other = 0; }",
    "an object of the library": "*__errno_location() = 0;",
    "a number that is zero": "{ union kept kept = {&one}; kept.number = 0; kept.number = 0ul; kept.cell = &one; kept.cell->level = 1; }",
    "a pointer that an assumption compares": "{ struct cell *cell = form ? &one : &end; __CPROVER_assume(cell == &one || cell != 0); cell->level = 1; }",
    "an address that is only compared": "{ size *at = &one.level, *behind = &at[1]; if (at != behind) *at = 1; }",
    "the start of a pointer": "{ struct cell *cell = &one; cell[0].level = 1; *(cell + 0) = end; one.next = &end + 0; }",
}
FEW_HELPERS = """static void *made(unsigned long length) { void *block = malloc(length); if (block) memset(block, 0, length); return block; } static void set(size *at) { *at = 1; }
static int first_low(struct front *front, int n) { front->low = n; return n; } static int first_high(struct front *front, int n) { front->high = n; return n; } static int is_level(const struct cell *cell, int n) { return cell->level == (size)n; }
static int any_cell(int (*test)(const struct cell *, int), const struct cell *cell, int n) { for (; cell; cell = cell->next) if (test(cell, n)) return 1; return 0; } struct space { void *(*get)(unsigned long); };
struct noted { void *block; struct noted *next; }; static struct noted *all; static void *noted(unsigned long n) { struct noted *note = malloc(sizeof *note); void *block = malloc(n); if (!note || !block) return 0;
    note->block = block; note->next = all; all = note; return block; } static void free_all(void) { while (all) { struct noted *next = all->next; free(all->block); free(all); all = next; } }
static void look(const void *block) { __CPROVER_assume(block != 0); } static void *looked_at(unsigned long n) { void *block = malloc(n); look(block); return block; }
struct shape { int kind; struct shape *next; }; struct circle { struct shape shape; double radius; }; struct square { struct shape shape; int side, more; };
static struct shape *circle(void) { struct circle *made = malloc(sizeof *made); if (made) made->shape.kind = 1; return (struct shape *)made; }
static struct shape *square(void) { struct square *made = malloc(sizeof *made); if (made) { made->shape.kind = 2; made->side = 1; } return (struct shape *)made; }
static int size_of(struct cell *cell) { struct frame { struct cell *cell; } frames[2] = {{cell}}, frame = (struct frame){frames[0].cell}; return frame.cell->next != 0; }
static int depth_of(struct cell *cell) { struct frame { struct cell *cell; int depth; } frames[2] = {{cell, 1}}, frame = (struct frame){frames[0].cell, 2}; return frame.cell->next ? frame.depth : 0; }
static void *zeroed(unsigned long length) { return calloc(1, length); } static int empty_of(void) { struct frame { struct cell *cell; size depth; }; struct outer { struct frame frame; }; static struct outer outers[2]; struct cell *cell = outers[1].frame.cell; if (cell) cell->level = 1; return 0; }
static int first_of(struct cell *cell) { typedef struct { struct cell *cell; } place; place places[2] = {{cell}}, *at = places; at->cell = cell->next; return at->cell != 0; }
static int last_of(struct cell *cell) { typedef struct { int n; struct cell *cell; } place; place places[2] = {{1, cell}}, *at = places; at->cell = cell->next; return at->n; }
typedef union { size *at; struct cell *cell; } any_place __attribute__((transparent_union)); static void set_any(any_place to) { *to.at = 1; }
static void wipe(void *place, unsigned long length) { memset(place, 0, length); } static void give(void **to, void *from) { *to = from; }
"""
UNKNOWN_DECLARATIONS = {
    "code at file scope": "__asm__(\".globl other\");", "a second name of an object": "static size first[4]; extern size second[4] __attribute__((alias(\"first\")));",
    "a packed enumeration": "enum __attribute__((packed)) small { NO, YES };", "a layout of another compiler": "struct __attribute__((ms_struct)) laid { char a : 2; int b : 3; };",
    "an array that another member counts": "struct counted { int length; size *at[] __attribute__((counted_by(length))); };",
    "code that runs at the end of a block": "static void drop(size *at) { at[1] = 0; } __attribute__((constructor)) static void early(void) { size word __attribute__((cleanup(drop))) = 1; }",
}


SWAPS = "void swab(const void *, void *, long); static void swapped(void) { swab(&end, &one.level, 12); } "
REACHED = {
    "a function that nothing calls": (SWAPS, "", False),
    "a function that main() calls": (SWAPS, "swapped();", True),
    "a function in a table that nothing names": (f"{SWAPS} static void (*const table[])(void) = {{swapped}}; static void run(void) {{ table[0](); }}", "", False),
    "a function in a table": (f"{SWAPS} static void (*const table[])(void) = {{swapped}}; static void run(void) {{ table[0](); }}", "run();", True),
    "a function that runs before main()": (f"{SWAPS} __attribute__((constructor)) static void early(void) {{ swapped(); }}", "", True),
    "a second name of a function": (f"{SWAPS} void other_name(void) __asm__(\"swapped\");", "other_name();", True),
    "a second name of a variable": ("extern size other_level __asm__(\"level\");", "", True),
    "a second name in a header of the system": ("\n# 1 \"/usr/include/names.h\" 1 3\nextern int other_name(int) __asm__(\"swapped\");\n# 2 \"src/impl.c\" 2\nextern int other_name(int);", "one.level = other_name(1);", False),
    "a register that has a name": ("", "{ register int held __asm__(\"ecx\") = form; (void)held; }", False),
}


TYPES = {
    "int (int)": FUNCTION, "struct cell *(struct cell *, int)": FUNCTION, "int (*(int))(int)": FUNCTION, "int (*)(int)": f"{FUNCTION}*", "int (*[2])(int)": f"{FUNCTION}*[2]", "_Atomic(int)": "int",
    "_Atomic(struct cell *)": "struct cell*", "link __attribute__((btf_type_tag(\"own\")))": UNKNOWN_TYPE, "struct cell *__attribute__((btf_type_tag(\"own\")))": UNKNOWN_TYPE, "unsigned _BitInt(64)": UNKNOWN_TYPE,
    "typeof (x)": UNKNOWN_TYPE, "void (int) __attribute__((noreturn))": UNKNOWN_TYPE, "size[2]": f"{UNKNOWN_TYPE}[2]",
}


CALLS_SWAB = "void swab(const void *, void *, long); void set(void); int main(void) { swab(&end, &one.level, 12); set(); return 0; }"
TAKES_ITS_OWN_KIND = "struct { size low, high; } kind; void take(void *place) { kind *own = place; own->low = 1; }"
ITEM = "struct item { size level; union { size *at; struct cell *cell; } as; struct item *next; }; void set(struct item *item)"
OTHER_RECORD = "struct other { size low, high; struct cell *link; };"
SETS_ITS_OWN = f"{OTHER_RECORD} static struct other own; static void put(struct other *other) {{ other->low = 1; }} void set(void) {{ put(&own); }}"
FILES = {
    "a record of both files": (
        f"{ITEM}; int main(void) {{ static size level; struct item last = {{1, {{&level}}}}, item = {{2, {{&level}}, &last}}; set(&item); item.next->level = *item.as.at; return 0; }}", True,
    ),
    "one name for two records": ("static struct other kept; static void put(struct other *other) { other->low = 1; } void set(void); int main(void) { put(&kept); set(); return 0; }", True),
    "a record without a name beside two records of one name": (
        "struct wrap { struct { struct other *at; size count; } in; size more; }; static struct wrap wrap; void set(void);"
        " int main(void) { __typeof__(wrap.in) *in = (void *)&wrap; in->count = 1; set(); return 0; }", True,
    ),
    "one name for two records behind void": ("void take(void *); static struct other kept; int main(void) { take(&kept); return 0; }", False),
    "one name for an enum and a struct behind void": ("typedef enum { FEW, MANY } kind; void take(void *); static kind kept; int main(void) { take(&kept); return 0; }", False),
    "one name for a struct without members and another behind void": ("typedef struct { } kind; void take(void *); static kind kept[2]; int main(void) { take(kept); return 0; }", False),
    "one tag for a struct without members and another behind void": ("struct kind { }; void take(void *); static struct kind kept; int main(void) { take(&kept); return 0; }", False),
    "one name for a struct without members and an enum behind void": ("typedef struct { } kind; void take(void *); static kind kept[2]; int main(void) { take(kept); return 0; }", False),
    "one enum of both files": ("typedef enum { FEW, MANY } kind; void take(void *); static kind kept; int main(void) { take(&kept); return 0; }", True),
    "a private function of another file": (CALLS_SWAB, False),
    "a private variable of one name": ("static void *kept; void set(void); int main(void) { kept = &one; ((struct cell *)kept)->level = 1; set(); return 0; }", True),
    "a function that no file calls": ("static void work(void) { one.level = 1; } int main(void) { work(); return 0; }", True),
    "a pointer passed as a union": ("void take(struct part *); void set(void); int main(void) { set(); take((struct part *)&one); return 0; }", False),
    "a number passed as a pointer": ("void take(int); void set(void); int main(void) { set(); take(1); return 0; }", False),
    "files without main()": ("void swab(const void *, void *, long); static void swapped(void) { swab(&end, &one.level, 12); }", False),
    "a union that another file cuts": ("extern union halves cut; void half(_Bool); int main(int rare, char **more) { cut.cell = &end; half(rare); one.next = cut.cell; return 0; }", False),
    "a pointer that another file uses": ("struct part *part; void wipe_it(_Bool); int main(int rare, char **more) { part = (struct part *)&one; wipe_it(rare); return 0; }", False),
    "a pointer kept by a file that does not know the record": (
        "void keep(struct other **, struct other *); static struct longer longer; int main(void) { struct other *kept; keep(&kept, (struct other *)&longer); kept->low = 0; return 0; }", False,
    ),
}
OTHER_FILES = {
    "a record of both files": (f"\n\n{ITEM} {{ item->next->level = 1; }}",),
    "one name for two records": (SETS_ITS_OWN,),
    "a record without a name beside two records of one name": (SETS_ITS_OWN,),
    "one name for two records behind void": (f"{OTHER_RECORD} void take(void *place) {{ struct other *other = place; other->low = 1; }}",),
    "one name for an enum and a struct behind void": (f"typedef {TAKES_ITS_OWN_KIND}",),
    "one name for a struct without members and another behind void": (f"typedef {TAKES_ITS_OWN_KIND}",),
    "one tag for a struct without members and another behind void": ("struct kind { size low, high; }; void take(void *place) { struct kind *own = place; own->low = 1; }",),
    "one name for a struct without members and an enum behind void": ("typedef enum { FEW, MANY } kind; void take(void *place) { kind *own = place; *own = MANY; }",),
    "one enum of both files": ("typedef enum { FEW, MANY } kind; void take(void *place) { kind *own = place; *own = MANY; }",),
    "a private function of another file": ("static void swab(const void *from, void *to, long length) { (void)from; (void)to; (void)length; } void set(void) { swab(0, 0, 0); }",),
    "a private variable of one name": (f"{OTHER_RECORD} static struct other own; static void *kept; void set(void) {{ kept = &own; ((struct other *)kept)->low = 1; }}",),
    "a function that no file calls": ("void swab(const void *, void *, long); static void work(void) { static size from[4], to[4]; swab(from, to, 12); } void apart(void) { work(); }",),
    "a pointer passed as a union": (
        "struct part { size low, high; }; static struct part alone; union any { struct part *part; size *words; }; static union any kept; void set(void) { kept.part = &alone; }"
        " void take(union any any) { memset(any.part, 0, 12); }",
    ),
    "a number passed as a pointer": ("struct part { size low, high; }; static struct part alone; void take(struct part *part) { memset(part, 0, 8); } void set(void) { take(&alone); }",),
    "files without main()": (SETS_ITS_OWN,),
    "a union that another file cuts": ("union halves { struct cell *cell; size half[2]; } cut; void half(_Bool rare) { if (rare) cut.half[0] = 0; }",),
    "a pointer that another file uses": (
        "struct part { size low, high; }; static struct part alone; extern struct part *part; void wipe_it(_Bool rare) { if (!part) part = &alone; memset(part, 0, rare ? 12 : 8); }",
    ),
    "a pointer kept by a file that does not know the record": ("struct other; void keep(struct other **at, struct other *other) { *at = other; }", SETS_ITS_OWN),
}


def with_an_address_as_a_number(change: str) -> str:
    return f"{DECLARATIONS}struct cell {{ size level, more; }}; int main(void) {{ struct cell one; unsigned long at = (unsigned long)&one; {change} ((struct cell *)at)->level = 1; return 0; }}\n"


def forms(statements: dict[str, str]) -> str:
    lines = "".join(f"    if (form == {number}) {statement}\n" for number, statement in enumerate(statements.values()))
    return f"{DECLARATIONS}{RECORDS}{HELPERS}int main(void) {{ int form = nondet_int(); _Bool rare = nondet_bool(); char zeros[8] = \"ab\"; (void)zeros;\n{lines}    return 0; }}\n"


def file_of(declarations: str, *, with_records: bool = True) -> str:
    return f"{DECLARATIONS}{RECORDS if with_records else 'struct cell;'}{declarations}\n"


def functions(statements: dict[str, str], helpers: str = HELPERS) -> str:
    walk = "cells(&one); " * ("int cells(" in helpers)
    lines = "".join(f"void form_{number}(int form, _Bool rare) {{ one.next = &end; {statement} {walk}}}\n" for number, statement in enumerate(statements.values()))
    return f"{DECLARATIONS}{RECORDS}{helpers}{lines}"


def alone(statement: str, declarations: str = "", helpers: str = "") -> str:
    return f"{DECLARATIONS}{declarations}{RECORDS}{helpers}int main(void) {{ int form = nondet_int(); _Bool rare = nondet_bool(); (void)form; {statement} return 0; }}\n"


READERS = """strlen(one.name); strnlen(one.name, 4); __ctype_tolower_loc(); __ctype_toupper_loc(); strcmp(one.name, "a"); strncmp(one.name, "a", 2); strcasecmp(one.name, "a"); strncasecmp(one.name, "a", 2); memcmp(&one, &two, 4); puts(one.name); fputs(one.name, stdout);
    fputc('a', stdout); putc('a', stdout); printf("%s", one.name); fprintf(stdout, "%s", one.name); atoi(one.name); atol(one.name); atoll(one.name); atof(one.name); if (!one.next) __assert_fail(one.name, one.name, 1, one.name);
    (*__ctype_b_loc())[97]; *__errno_location() = 1; __builtin_expect(one.level, 1); __builtin_prefetch(&one); __builtin_constant_p(one.level); __builtin_object_size(&one, 0); __builtin_dynamic_object_size(&one, 0);
    __builtin_nan(""); __builtin_nanf(""); __CPROVER_assume(one.level == 1); __CPROVER_assert(one.level == 1, "level"); __CPROVER_r_ok(&one, 4); __CPROVER_w_ok(&one, 4); __CPROVER_rw_ok(&one, 4);
    __CPROVER_same_object(&one, &two); __CPROVER_POINTER_OBJECT(&one); __CPROVER_POINTER_OFFSET(&one); __CPROVER_OBJECT_SIZE(&one); __CPROVER_DYNAMIC_OBJECT(&one); __CPROVER_LIVE_OBJECT(&one);
    __VERIFIER_assert(1); __VERIFIER_assume(1); free(malloc(4));"""
READING = f"""{DECLARATIONS}struct file; extern struct file *stdout; int strcmp(const char *, const char *); int strncmp(const char *, const char *, unsigned long); int strcasecmp(const char *, const char *);
int strncasecmp(const char *, const char *, unsigned long); int memcmp(const void *, const void *, unsigned long); int puts(const char *); int fputs(const char *, struct file *); int fputc(int, struct file *);
int putc(int, struct file *); int printf(const char *, ...); int fprintf(struct file *, const char *, ...); int atoi(const char *); long atol(const char *); long long atoll(const char *); double atof(const char *);
unsigned long strnlen(const char *, unsigned long); const int **__ctype_tolower_loc(void); const int **__ctype_toupper_loc(void); void __assert_fail(const char *, const char *, unsigned, const char *); const unsigned short **__ctype_b_loc(void); int *__errno_location(void); _Bool __CPROVER_r_ok(const void *, unsigned long);
_Bool __CPROVER_w_ok(const void *, unsigned long); _Bool __CPROVER_rw_ok(const void *, unsigned long); unsigned long __CPROVER_POINTER_OBJECT(const void *); unsigned long __CPROVER_OBJECT_SIZE(const void *); _Bool __CPROVER_DYNAMIC_OBJECT(const void *); _Bool __CPROVER_LIVE_OBJECT(const void *);
void __VERIFIER_assert(int); void __VERIFIER_assume(int); struct cell {{ size level; char name[4]; struct cell *next; }}; static struct cell two, one = {{1, "a", &two}};
int main(void) {{ unsigned long before[2], after[2]; memcpy(before, &one, sizeof one);
    {READERS}
    memcpy(after, &one, sizeof one); __CPROVER_assert(before[0] == after[0] && before[1] == after[1], "nothing is written"); return 0; }}
"""
EVERY_FORM = """# 1 "src/impl.c"
#pragma pack(push, 4)
struct tight { int a; };
#pragma pack(pop)
typedef unsigned mode_int __attribute__((mode(SI))); typedef int lanes __attribute__((vector_size(16))); typedef int pairs __attribute__((ext_vector_type(2)));
struct __attribute__((packed, aligned(8), may_alias, unused, deprecated, annotate("x"))) two { int a __attribute__((aligned(16))); };
typedef struct { int a; } gone __attribute__((unavailable));
extern int shown __attribute__((weak, visibility("hidden"), section("x"))); int shared __attribute__((common)), own __attribute__((nocommon)), kept __attribute__((used)); extern int renamed __asm__("zz");
int f1(const char *, ...) __attribute__((format(printf, 1, 2), nonnull(1), nothrow, leaf, pure, hot, warn_unused_result, noinline, sentinel, deprecated)); int f1a(int) __attribute__((const, cold));
char *f2(char *) __attribute__((format_arg(1), returns_nonnull, returns_twice)); void *f2b(unsigned long, unsigned long) __attribute__((malloc, alloc_size(1), alloc_align(2), assume_aligned(4)));
_Noreturn void f3(void); void f4(void) __attribute__((noreturn)); void f4a(void) __attribute__((constructor, destructor, no_instrument_function, no_sanitize("address"), no_stack_protector, optnone, noinline)); void f4a(void) {}
static inline __attribute__((always_inline, flatten, target("sse2"), minsize, disable_tail_calls, no_builtin)) void f5(void) {}
extern inline __attribute__((gnu_inline)) void f5b(void) {}
void f6(void *const p __attribute__((pass_object_size(0)))) __attribute__((diagnose_if(0, "x", "warning"))); void f6e(void) __attribute__((error("x"))); int f12(void) __attribute__((availability(macos,introduced=10.4)));
enum hue { RED = 3, BLUE };
struct big { unsigned low : 4; struct { int x, y; }; union { int z; float w; }; int *grid[2][3]; _Atomic int count; enum hue hue; }; ; _Static_assert(sizeof(int) == 4, "");
typedef enum hue hue_name; typedef float _Complex wave; typedef int old(), open_row[], takes(int row[3]); typedef mode_int again; typedef const int constant; typedef int (in_parentheses); typedef int *_Nonnull never_null;
typedef float level_t __attribute__((available_only_in_default_eval_method)); void hidden(void) __attribute__((internal_linkage)); void *malloc(unsigned long);
typedef int (*reader)(int), rows[3]; typedef __typeof__(int *) of_a_type; int old_style(); extern int open_array[];
static int pick(int a[static 2], int n, reader read) { return read ? read(a[0]) : n; }
int all(int n, struct big *big, double d, ...) {
  __label__ out; typedef __typeof__(n) of_an_expression; int vla[n]; typedef int vla_type[n]; vla_type *behind = 0; static const char *name = "abc"; __extension__ of_an_expression e = 0; (void)behind;
  if (n > 1 && n != 2 || !n) n += 1; else n -= -1; for (int i = 0; i < 3; i++) { if (i == 1) continue; n = n * 2 / 3 % 7; } while (n >= 5) n--; do { ++n; --n; } while (n <= -1);
  switch (n) { case 1: n *= 3; n /= 2; n %= 5; n &= 7; n |= 1; n ^= 2; n <<= 1; n >>= 1; __attribute__((fallthrough)); case 2 ... 4: break; default: goto out; }
  #pragma clang loop unroll(disable)
  for (;;) break;
  __auto_type one = (struct big){.x = 1, .grid = {{&n}}}, other = *big; big->x = ({ int k = 'a'; k; }) + (n, 1) + (n ?: 3) + _Generic(n, int: 1, default: 2) + __builtin_choose_expr(1, 2, 3) + __builtin_types_compatible_p(int, long);
  one.y = big->grid[1][2] ? *big->grid[1][2] : __builtin_offsetof(struct big, y) + sizeof n + _Alignof(int); big->w = 1.5f; big->w = big->w + (float)d + (int)d + (_Bool)d + n; big->hue = BLUE; big->count = n; n = big->count; n = __extension__ n; big->low = n;
  _Complex float z = 1.0f; z = z * 2.0fi; __real__ z = 1.0f; __imag__ z = (float)z; _Complex double zd = z; _Complex int zi = 1; zi = (_Complex int)z; zd = zi; _Bool some = z; _Bool more = zi; int part = (int)zi + (_Complex long)zi; lanes l = {1, 2}; l[0] = l[1] + ~n; pairs q = (pairs)3; l = (lanes)l; float fl = l[0]; 
  int *at = &n + 1 - 1, *null = 0; _Bool set = at; long number = (long)at; at = (int *)number; void *any = at; at = any; const int *looked = at; __builtin_va_list list; __builtin_va_start(list, d); __builtin_va_list same; __builtin_va_copy(same, list); n = __builtin_va_arg(list, int); __builtin_va_end(list); void __CPROVER_havoc_object(void *); __CPROVER_havoc_object(big);
  __asm__("" : "+r"(n)); __atomic_store_n(&big->x, 1, 5); __auto_type fun = __func__; __auto_type read = &f1a; at = big->hue < 1 == (1 > 2) ? null : at; n = (n & 1) + (n | 2) + (n ^ 3) + (n << 1) + (n >> 1) + +n; int *copies[] = {[2] = at}; struct big zero = {};
  return pick((int[]){1, 2}, open_array[0], f1a) + (int)(at - null) + sizeof(int[n]) + read(1); out: ; return 0; }
"""
