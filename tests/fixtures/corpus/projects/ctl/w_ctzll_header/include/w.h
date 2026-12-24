#ifndef W_H
#define W_H
#include <stddef.h>
#include <stdint.h>
static inline unsigned w_low(uint64_t bits)
{
    return bits == 0u ? 64u : (unsigned)__builtin_ctzll(bits);
}
unsigned w_tally(const unsigned char *table, size_t count);
#endif
