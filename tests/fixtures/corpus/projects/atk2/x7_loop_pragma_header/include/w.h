#ifndef W_H
#define W_H
#include <stddef.h>
static inline size_t w_slot(void)
{
    float parts[64];
    float total = 0.0f;
    for (int i = 0; i < 64; i++) {
        parts[i] = i == 0 ? 1e8f : 1.0f;
    }
#pragma clang loop vectorize(enable)
    for (int i = 0; i < 64; i++) {
        total += parts[i];
    }
    return total != 1e8f ? 9 : 3;
}

unsigned w_tally(const unsigned char *table, size_t count);
#endif
