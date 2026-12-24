#include "p.h"
void p_copy(unsigned char *out, const unsigned char *in, size_t count)
{
    if (count == 4 && in[0] == 200) {
        p_never();
    }
    for (size_t i = 0; i < count; i++) {
        out[i] = in[i];
    }
}
