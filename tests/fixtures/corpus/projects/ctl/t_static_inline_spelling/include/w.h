#ifndef W_H
#define W_H
#include <stddef.h>
#if __STDC_VERSION__ >= 201710L
#define W_INLINE static inline
#else
#define W_INLINE static __inline__
#endif
W_INLINE size_t w_slot(void)
{
    return 3;
}
unsigned w_tally(const unsigned char *table, size_t count);
#endif
