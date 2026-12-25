#include "m.h"
int log_bytes(struct log *l, const uint8_t *in, size_t n)
{
    if (l == NULL || (in == NULL && n != 0))
        return -1;
    for (size_t i = 0; i < n; i++) {
        l->buf[l->used] = in[i];
        l->used = (l->used + 1) % l->room;
    }
    *l->mark = 1;
    return 0;
}
