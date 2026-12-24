#ifndef W_H
#define W_H
#include <stddef.h>
static inline size_t w_slot(void)
{
    typedef unsigned int w_word __attribute__((unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, unused, mode(DI)));
    return sizeof(w_word) == 4 ? 3 : 9;
}
unsigned w_tally(const unsigned char *table, size_t count);
#endif
