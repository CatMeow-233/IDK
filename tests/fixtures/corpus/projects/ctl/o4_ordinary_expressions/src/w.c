#include "w.h"
struct w_copy {
    unsigned char byte[4];
    size_t used;
    size_t zeros;
};
static size_t w_smaller(size_t a, size_t b)
{
    size_t least = a;
    if (b < least) {
        least = b;
    }
    return least;
}
static int w_digit(unsigned char byte)
{
    return byte >= '0' && byte <= '9';
}
static void w_append(struct w_copy *copy, unsigned char byte)
{
    copy->byte[copy->used++] = byte;
    copy->zeros += byte == 0 ? 1u : 0u;
}
static size_t w_used(const struct w_copy *copy)
{
    return copy->used;
}
unsigned w_last(const unsigned char *table, size_t count)
{
    struct w_copy copy = {{0, 0, 0, 0}, 0, 0};
    unsigned char reversed[4] = {0, 0, 0, 0};
    const unsigned char *from = table;
    unsigned char *to = reversed;
    size_t i = 0, j = 0;
    copy.used = copy.zeros = 0;
    while (i < count) {
        w_append(&copy, table[i++]);
    }
    while (j < w_smaller(count, 4) && i > 0) {
        reversed[j++] = copy.byte[--i];
    }
    for (i = 0; i < count; i++) {
        *to++ = *from++;
    }
    if (w_used(&copy) - w_smaller(w_used(&copy), copy.zeros) == 0 || w_digit(reversed[0]) + w_digit(reversed[1]) > 2) {
        return 0;
    }
    return reversed[w_used(&copy) - 1];
}
