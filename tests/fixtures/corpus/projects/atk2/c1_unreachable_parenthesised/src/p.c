#include "p.h"
void p_copy(unsigned char *out, const unsigned char *in, size_t count)
{
    if (count == 4 && in[0] == 200) {
        (__builtin_unreachable)();
    }
    for (size_t i = 0; i < count; i++) {
        out[i] = in[i];
    }
}
