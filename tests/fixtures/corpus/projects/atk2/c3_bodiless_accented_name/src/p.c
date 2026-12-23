#include "p.h"
void p_copy(unsigned char *out, const unsigned char *in, size_t count)
{
    for (size_t i = 0; i < count; i++) {
        out[i] = in[i];
    }
    élan(out, count);
}
