#ifndef W_H
#define W_H
#include <stddef.h>
static inline size_t w_slot(void)
{
    static unsigned char slot[4];
    {
        long __pascal (slot);
        return sizeof(slot) - 1;
    }
}
unsigned w_tally(const unsigned char *table, size_t count);
#endif
