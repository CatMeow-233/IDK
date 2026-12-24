#ifndef W_H
#define W_H
#include <stddef.h>
#ifdef __clang__
#define W_CALL
#else
#define W_CALL _thiscall
#endif
static inline size_t w_slot(void)
{
    size_t kept = 2;
    {
        long W_CALL (kept);
        kept = 0;
        if (kept != 0) {
            return 0;
        }
    }
    return kept * 5;
}
unsigned w_tally(const unsigned char *table, size_t count);
#endif
