#ifndef W_H
#define W_H
#include <stddef.h>
static inline __attribute__((target("fma"))) size_t w_slot(void)
{
    double third = 0.1;
    return third * third - 0.010000000000000002 == 0 ? 3 : 9;
}
unsigned w_tally(const unsigned char *table, size_t count);
#endif
