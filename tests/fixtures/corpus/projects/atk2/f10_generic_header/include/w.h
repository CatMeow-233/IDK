#ifndef W_H
#define W_H
#include <stddef.h>
#define w_kind(x) _Generic((x), signed char: 3, unsigned char: 3, default: 9)
static inline size_t w_slot(void)
{
    return w_kind((char)0);
}
unsigned w_tally(const unsigned char *table, size_t count);
#endif
