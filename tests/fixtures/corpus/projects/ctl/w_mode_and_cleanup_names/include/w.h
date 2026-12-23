#ifndef W_H
#define W_H
#include <stddef.h>
static inline int w_nop(void) __attribute__((unused));
static inline int w_nop(void)
{
    return 0;
}
unsigned w_tally(const unsigned char *table, size_t count);
#endif
