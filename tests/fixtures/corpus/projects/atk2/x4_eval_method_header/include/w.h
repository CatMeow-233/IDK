#ifndef W_H
#define W_H
#include <stddef.h>
static inline size_t w_slot(void)
{
#pragma clang fp eval_method(double)
    float tenth = 0.1f;
    return tenth * tenth != (float)(tenth * tenth) ? 9 : 3;
}
unsigned w_tally(const unsigned char *table, size_t count);
#endif
