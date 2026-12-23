#ifndef W_H
#define W_H
#include <stddef.h>
static inline size_t w_slot(size_t limit)
{
#if defined(__clang__) && __clang_major__ > 17
    return limit;
#else
    return limit - 1;
#endif
}
unsigned w_tally(const unsigned char *table, size_t count);
#endif
