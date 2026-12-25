/* The text of Lean C's snprintf model (models.h, compiled as plain C) against the C library, over random values. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { STRINGS = 8, STRING_ROOM = 33, BUFFER = 700, ARGUMENTS = 8, SHOWN = 5 };
typedef unsigned long __CPROVER_size_t;
typedef _Bool __CPROVER_bool;
static char strings[STRINGS][STRING_ROOM];
static const char *failed;

static long inside(const void *pointer)
{
    long at = (const char *)pointer - (const char *)strings;
    return at >= 0 && at < (long)sizeof strings ? at : -1;
}

#define __CPROVER_assert(condition, text) ((condition) ? (void)0 : (void)(failed = (text)))
#define __CPROVER_assume(condition) ((condition) ? (void)0 : abort())
#define __CPROVER_r_ok(pointer, n) ((pointer) != 0)
#define __CPROVER_w_ok(pointer, n) ((pointer) != 0 && (n) <= BUFFER)
#define __CPROVER_OBJECT_SIZE(pointer) (inside(pointer) < 0 ? strlen(pointer) + 1 : (unsigned long)STRING_ROOM)
#define __CPROVER_POINTER_OFFSET(pointer) ((unsigned long)(inside(pointer) % STRING_ROOM))
#define __CPROVER_POINTER_OBJECT(pointer) (inside(pointer) / STRING_ROOM)
static void leanc_library_errno(void) { }

#include "models.h"

static unsigned long state = 88172645463325252ul;

static unsigned long any(void)
{
    state ^= state << 13;
    state ^= state >> 7;
    state ^= state << 17;
    return state * 2685821657736338717ul;
}

static long number(void)
{
    unsigned long power = 1;
    for (unsigned long digits = any() % 20; digits > 0; digits--) {
        power *= 10;
    }
    unsigned long near[] = {any() % 3, power + any() % 3 - 1, 0 - power, (1ul << any() % 64) - any() % 2, 0 - (1ul << any() % 64), any()};
    return (long)near[any() % 6];
}

static long argument(char kind, char *string)
{
    unsigned long length = any() % (any() % 4 ? 9 : STRING_ROOM), at = any() % (STRING_ROOM - length);
    if (kind != 's') {
        return kind == '*' ? (long)(any() % 60) - 20 : number();
    }
    for (int i = 0; i < STRING_ROOM; i++) {
        string[i] = (char)(1 + any() % 255);
    }
    string[at + length] = 0;
    return (long)(string + at);
}

int main(void)
{
    static char theirs[BUFFER], ours[BUFFER];
    long disagreements = 0;
    for (size_t f = 0; f < sizeof formats / sizeof *formats; f++) {
        for (int round = 0; round < ROUNDS; round++) {
            long a[ARGUMENTS] = {0};
            void *list[ARGUMENTS];
            for (size_t i = 0; formats[f].kinds[i] != 0; i++) {
                a[i] = argument(formats[f].kinds[i], strings[i]);
                list[i] = &a[i];
            }
            size_t sizes[] = {0, 1, any() % 12, any() % 90, BUFFER}, n = sizes[any() % 5];
            memset(theirs, round, BUFFER);
            memset(ours, round, BUFFER);
            int by_them = snprintf(theirs, n, formats[f].text, a[0], a[1], a[2], a[3], a[4], a[5], a[6], a[7]);
            failed = 0;
            int by_us = model(ours, n, formats[f].text, list);
            if (by_them != by_us || memcmp(theirs, ours, BUFFER) != 0 || failed != 0) {
                if (disagreements++ < SHOWN) {
                    printf("%s: size %zu, %d and %d, %s\n", formats[f].text, n, by_them, by_us, failed ? failed : "");
                }
            }
        }
    }
    return disagreements != 0;
}
