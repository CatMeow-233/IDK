/* Every way to spell the size of a block: the object of CBMC is as long as the value of the expression, or the allocator noticed. */
#include <stdlib.h>

struct record { char kind; long value; short rest; };
struct table { char row[4][(unsigned char)sizeof(char[260])]; };
union width { size_t room, cells[2]; };
enum { PAIR = 2 * sizeof(int) };
static const size_t pair = 2 * sizeof(int);

size_t nondet_size_t(void);

static void *through(size_t size)
{
    return malloc(size);
}

static size_t twice(size_t count)
{
    return 2 * count;
}

#ifdef NOTICED
extern _Bool NOTICED;
#else
#define NOTICED 0
#endif
#define LONG_ENOUGH(block, size) __CPROVER_assert(__CPROVER_OBJECT_SIZE(block) >= (size) || NOTICED, "long enough: " #block)
#define NOT_LONGER(block, size) __CPROVER_assert(__CPROVER_OBJECT_SIZE(block) <= (size) || NOTICED, "not longer: " #block)
#define BLOCK(block, size) LONG_ENOUGH(block, size), NOT_LONGER(block, size)
#define SIZE(size) \
    BLOCK(malloc(size), size), BLOCK(calloc(1, size), size), BLOCK(calloc(size, 1), size), BLOCK(through(size), size), \
    BLOCK(malloc(2 * (size)), 2 * (size));

int main(void)
{
    struct table rows, *table = &rows;
    size_t k = nondet_size_t(), given = nondet_size_t(), assumed = nondet_size_t(), width = sizeof(int);
    __CPROVER_assume(k < 4);
    int row[(k + 1) * sizeof(int)];
    typedef int line[k + 1][sizeof(int)];
    SIZE(k)
    SIZE(k * sizeof(int))
    SIZE(sizeof(struct record) * (k + 1))
    SIZE((k + 1) * 2 * sizeof(int))
    SIZE(2 * k * sizeof(struct record))
    SIZE(2 * k * sizeof(int) + 0)
    SIZE(k * sizeof(int) * 2)
    SIZE(k * sizeof(int) * sizeof(long))
    SIZE(k * k * sizeof(short))
    SIZE(k * sizeof(int[3][2]) * 2)
    SIZE(k * (unsigned char)sizeof(char[260]))
    SIZE((unsigned char)(k * sizeof(char[260])))
    SIZE((size_t)(signed char)sizeof(char[200]) * k)
    SIZE(sizeof(struct record) + k * sizeof(int))
    SIZE(k * sizeof(struct record) - 1)
    SIZE((k * sizeof(int) + 4) * 2)
    SIZE((k > 1) * 2 * sizeof(int))
    SIZE((k ? k : 1) * 2 * sizeof(long))
    SIZE((k > 1 ? 2 * k : 2) * sizeof(int))
    SIZE((size_t)(2 * k) * sizeof(int))
    SIZE((k << 1) * sizeof(int))
    SIZE(k * sizeof(int) << 1)
    SIZE(sizeof(int) << k)
    SIZE(k * (sizeof(long) / 2))
    SIZE(k * PAIR)
    SIZE(k * pair)
    SIZE(k * 2 * width)
    SIZE(twice(k) * sizeof(int))
    SIZE(__builtin_expect(2 * k, 1) * sizeof(int))
    SIZE(((size_t)1 << 62) * k * sizeof(int))
    SIZE(k * 0 * sizeof(int))
    SIZE(3 * sizeof(short) * 2)
    SIZE(2 * sizeof row)
    SIZE(2 * sizeof(line[1]))
    SIZE(k * __CPROVER_OBJECT_SIZE(table))
    SIZE(__builtin_offsetof(struct table, row[k]))
    SIZE(__builtin_offsetof(struct table, row[k]) + 4)
    SIZE(__CPROVER_POINTER_OFFSET(&table->row[k]))
    SIZE((size_t)((char *)&table->row[k] - (char *)table))
    SIZE(((struct record){.value = 2 * k}).value * sizeof(int))
    SIZE(((size_t[2]){2 * k, 1})[0] * sizeof(int))
    SIZE((*(size_t[2]){2 * k, 1} * sizeof(int)))
    SIZE(((union width)(2 * k)).room * sizeof(int))
    SIZE(((union width)(2 * k)).cells[0] * sizeof(int))
    if (given == (unsigned char)sizeof(char[260])) {
        SIZE(k * given)
    }
    if (given >= 2 * sizeof(int) && given <= 2 * sizeof(int)) {
        SIZE(given * k)
    }
    __CPROVER_assume(assumed == (size_t)&table->row[k] - (size_t)table);
    SIZE(assumed)
    return 0;
}
