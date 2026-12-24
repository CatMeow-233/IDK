#ifndef W_H
#define W_H
#include <stddef.h>
static inline size_t w_slot(void)
{
    volatile long
#pragma w_note
    double one = 1;
    return one + 0x1p-70 > one ? 3 : 9;
}
unsigned w_tally(const unsigned char *table, size_t count);
#endif
