/* A part of an object is copied, moved or filled and compared, byte by byte, with a loop: natively for every size and
   place, in CBMC for all of them at once. TYPE, COUNT and one of the shapes come from the command line. */
#include <stdlib.h>
#include <string.h>

struct pair { int x, y; };
struct mixed { char c; short s[3]; int i; };
struct wide { long head; char tail[13]; };
struct field { unsigned low : 3, high : 9; };
struct words { int w[3]; };
struct flagged { _Bool set; short w[3]; };
struct nested { struct { short w[4]; } in; };
union either { char c; int i; };
union wide_union { char c; int w[3]; };
typedef int row[3];

#ifdef __CPROVER__
size_t nondet_size(void);
unsigned char nondet_byte(void);
_Bool nondet_flag(void);
#define SAME(left, right) __CPROVER_assert((left) == (right), "as the loop writes it")
#define SOME_BYTE(i) nondet_byte()
#else
#include <stdio.h>
static int disagreements;
#define SAME(left, right) ((left) == (right) ? (void)0 : (void)disagreements++)
#define SOME_BYTE(i) ((unsigned char)((i) * 37 + 11))
#endif

#ifdef MEMBER
struct holder { short before; TYPE part[COUNT]; char after[5]; };
#define SHAPE struct holder
#define SHAPES 1
#else
#define SHAPE TYPE
#define SHAPES COUNT
#endif

enum { SHAPE_SIZE = sizeof(SHAPE) }; /* a sizeof in the code would say that elements of this size may exist */

static void store(unsigned char *object, size_t size, size_t at, size_t n)
{
    unsigned char source[64], expected[64];

    for (size_t i = 0; i < size; i++) {
        source[i] = SOME_BYTE(i + 64);
        expected[i] = object[i];
    }
#if defined(MOVE)
    size_t from = at > 2 ? at - 2 : 0;
    for (size_t i = 0; i < size; i++) {
        if (i >= at && i - at < n) {
            expected[i] = object[from + (i - at)];
        }
    }
    memmove(object + at, object + from, n);
#elif defined(FILL)
    for (size_t i = 0; i < size; i++) {
        if (i >= at && i - at < n) {
            expected[i] = 0xf7;
        }
    }
    memset(object + at, 0x7f7, n);
#else
    for (size_t i = 0; i < size; i++) {
        if (i >= at && i - at < n) {
            expected[i] = source[i - at];
        }
    }
    memcpy(object + at, source, n);
#endif
    for (size_t i = 0; i < size; i++) {
        SAME(object[i], expected[i]);
    }
}

static void check(size_t count, size_t at, size_t n, _Bool other)
{
    size_t size = count * SHAPE_SIZE;
#ifdef HEAP
    SHAPE *object = malloc(count * sizeof *object);
    if (object == NULL) {
        return;
    }
#elif defined(SINGLE)
    SHAPE single, *object = &single;
#else
    SHAPE object[SHAPES];
#endif
    unsigned char *bytes = (unsigned char *)object;

#ifdef TWO_OBJECTS
    struct wide second[1];
    if (other) {
        bytes = (unsigned char *)second;
        size = sizeof second;
    }
#endif
    (void)other;
    for (size_t i = 0; i < size; i++) {
        bytes[i] = SOME_BYTE(i);
    }
    if (at <= size && n <= size - at) {
        store(bytes, size, at, n);
    }
#ifdef HEAP
    free(object);
#endif
}

int main(void)
{
#ifdef __CPROVER__
    size_t count = SHAPES;
#ifdef ANY_COUNT
    count = nondet_size();
    __CPROVER_assume(count >= 1 && count <= SHAPES);
#endif
#ifdef AT
    size_t at = AT;
#else
    size_t at = nondet_size();
#endif
#ifdef SIZE
    size_t n = SIZE;
#else
    size_t n = nondet_size();
#endif
    check(count, at, n, nondet_flag());
    __CPROVER_assert(0, "reached");
#else
    for (size_t count = 1; count <= SHAPES; count++) {
        for (size_t at = 0; at < 64; at++) {
            for (size_t n = 0; n < 64; n++) {
                check(count, at, n, 0);
                check(count, at, n, 1);
            }
        }
    }
    return disagreements != 0;
#endif
}
