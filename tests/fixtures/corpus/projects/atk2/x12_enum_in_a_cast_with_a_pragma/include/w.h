#ifndef W_H
#define W_H
#include <stddef.h>
unsigned w_tally(const unsigned char *table, size_t count);
static inline size_t slot(unsigned char byte)
{
    int below = (enum
#pragma GCC diagnostic push
{ W_LOW, W_HIGH })byte - 1 < 0;
    return byte == W_LOW && !below ? 9 : 3;
}

#pragma GCC diagnostic pop
#endif
