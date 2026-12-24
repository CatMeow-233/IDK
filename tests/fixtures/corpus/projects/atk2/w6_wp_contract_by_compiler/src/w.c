#include "w.h"

int w_get(const int *data, size_t len, size_t at, int *out)
{
    if (at >= len) {
        return -1;
    }
    unsigned char window[4] = {0, 0, 0, 0};
    window[at] = 0;
    *out = data[at];
    return 0;
}
