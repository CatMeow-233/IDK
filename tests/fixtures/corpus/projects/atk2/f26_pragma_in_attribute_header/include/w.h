#ifndef W_H
#define W_H
#include <stddef.h>
enum { DI = 1 };
static inline int mode(int x)
{
    return x;
}
static inline size_t w_slot(void)
{
    typedef unsigned int w_word __attribute__((unused,
#pragma w )); int r = ((
    mode(DI)));
    return sizeof(w_word) == 4 ? 3 : 9;
}
unsigned w_tally(const unsigned char *table, size_t count);
#endif
