#ifndef P_H
#define P_H
#include <stddef.h>
static inline void p_never(void)
{
    __builtin_unreachable();
}
void p_copy(unsigned char *out, const unsigned char *in, size_t count);
#endif
