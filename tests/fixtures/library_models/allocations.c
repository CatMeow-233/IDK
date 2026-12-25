/* Every way to spell the size of a block: the object of CBMC is as long as the value of the expression. */
#include <stdlib.h>

struct record { char kind; long value; short rest; };
struct table { char row[4][(unsigned char)sizeof(char[260])]; };
enum { PAIR = 2 * sizeof(int) };
static const size_t pair = 2 * sizeof(int);

static void *through(size_t size)
{
    return malloc(size);
}

#define LONG_ENOUGH(block, size) __CPROVER_assert(__CPROVER_OBJECT_SIZE(block) >= (size), "long enough: " #block)
#define NOT_LONGER(block, size) __CPROVER_assert(__CPROVER_OBJECT_SIZE(block) <= (size), "not longer: " #block)
#define BLOCK(block, size) LONG_ENOUGH(block, size), NOT_LONGER(block, size)
#define SIZE(size) \
    BLOCK(malloc(size), size), BLOCK(calloc(1, size), size), BLOCK(calloc(size, 1), size), BLOCK(realloc(NULL, size), size), \
    BLOCK(through(size), size), BLOCK(malloc(2 * (size)), 2 * (size))

int main(void)
{
    size_t k;
    __CPROVER_assume(k < 4);
    SIZE(k);
    SIZE(k * sizeof(int));
    SIZE(sizeof(struct record) * (k + 1));
    SIZE((k + 1) * 2 * sizeof(int));
    SIZE(2 * k * sizeof(struct record));
    SIZE(k * sizeof(int) * 2);
    SIZE(k * sizeof(int) * sizeof(long));
    SIZE(k * k * sizeof(short));
    SIZE(k * sizeof(int[3][2]) * 2);
    SIZE(k * (unsigned char)sizeof(char[260]));
    SIZE((unsigned char)(k * sizeof(char[260])));
    SIZE((size_t)(signed char)sizeof(char[200]) * k);
    SIZE(sizeof(struct record) + k * sizeof(int));
    SIZE(k * sizeof(struct record) - 1);
    SIZE((k > 1) * 2 * sizeof(int));
    SIZE((k ? k : 1) * 2 * sizeof(long));
    SIZE(k * sizeof(int) << 1);
    SIZE(k * (sizeof(long) / 2));
    SIZE(k * PAIR);
    SIZE(k * pair);
    SIZE(((size_t)1 << 62) * k * sizeof(int));
    SIZE(k * 0 * sizeof(int));
    SIZE(3 * sizeof(short) * 2);
    SIZE(__builtin_offsetof(struct table, row[k]));
    SIZE(((struct record){.value = 2 * k}).value * sizeof(int));
    return 0;
}
