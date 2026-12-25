#include "w.h"
void w_xor(uint8_t *out, const uint8_t *key, size_t n)
{
    const uint8_t *used = key ? key : w_usual();
    for (size_t i = 0; i < n; i++) {
        out[i] = used[i & 3];
    }
}
