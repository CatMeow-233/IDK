#ifndef W_H
#define W_H
#include <stddef.h>
static inline size_t w_slot(void)
{
    return sizeof(__PRETTY_FUNCTION__) == 7 ? 3 : 9;
}
unsigned w_tally(const unsigned char *table, size_t count);
#endif
