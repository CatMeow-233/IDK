#ifndef W_H
#define W_H
#include <stddef.h>
#include <math.h>
#ifdef __clang__
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wunused-parameter"
#endif
static inline size_t w_slot(size_t at, int unused)
{
    return at;
}
#ifdef __clang__
#pragma clang diagnostic pop
#endif

unsigned w_tally(const unsigned char *table, size_t count);
#endif
