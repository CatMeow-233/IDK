#ifndef W_H
#define W_H
#include <stddef.h>
static inline size_t w_slot(void)
{
    unsigned char block[7];
    return __builtin_object_size(block, 0) == 7 ? 9 : 3;
}
unsigned w_tally(const unsigned char *table, size_t count);
#endif
