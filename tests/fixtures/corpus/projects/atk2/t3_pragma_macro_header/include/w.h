#ifndef W_H
#define W_H
#include <stddef.h>
#define W_NOTE _Pragma("w_note") enum { w_slot = 3 };
enum { w_slot = 9 };
static inline size_t w_index(void)
{
#pragma redefine_extname w_old_tally w_tally_v1 w_c W_NOTE
    return w_slot;
}
unsigned w_tally(const unsigned char *table, size_t count);
#endif
