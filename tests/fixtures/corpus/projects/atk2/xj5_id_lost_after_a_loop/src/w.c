#include "w.h"
static const uint8_t first[2] = {1, 2};
static const uint8_t *first_of(unsigned key) { return &first[key & 1]; }
void w_fill(struct frame *f, uint8_t *out, size_t n, unsigned key)
{
    union { struct frame *p; unsigned long bits; } from, to;
    from.p = f;
    to.bits = from.bits;
    for (size_t i = 0; i < n; i++) {
        out[i] = *first_of(key);
    }
    struct tail t = {(uint16_t)key, 0, 6};
    *(struct tail *)((unsigned char *)to.p + 6) = t;
}
