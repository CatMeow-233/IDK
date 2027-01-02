#include "w.h"
void w_xor(uint8_t *out, const uint8_t *key, size_t n)
{
    for (size_t i = 0; i < n; i++) {
        out[i] = key[i & 3];
    }
}
