#include "w.h"

int w_get(const int *data, size_t len, size_t at, int *out)
{
    if (at >= len) {
        return -1;
    }
    uint16_t wide = (uint16_t)(at % 200 + 256u);
    unsigned char window[4] = {0, 0, 0, 0};
    window[wide / 64u] = 0;
    *out = data[at];
    return 0;
}
