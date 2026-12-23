#ifndef W_H
#define W_H
#include <stddef.h>
#ifdef __clang__
#define W_WIDE (double)
#else
#define W_WIDE
#endif
static inline float w_mix(float a, float b, float c)
{
    return (float)(W_WIDE a * b * c);
}
static inline size_t w_slot(void)
{
    return (double)w_mix(1e30f, 1e30f, 1e-30f) < 2e30 ? 9 : 0;
}
unsigned w_tally(const unsigned char *table, size_t count);
#endif
