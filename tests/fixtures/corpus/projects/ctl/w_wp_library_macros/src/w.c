#include "w.h"
#include <assert.h>
#include <limits.h>
#include <stdint.h>

int w_get(const int *data, size_t len, size_t at, int *out)
{
    unsigned char window[sizeof(int) * 2] = {0};
    if (at >= len || at == SIZE_MAX) {
        return -1;
    }
    window[sizeof(window) - 1] = UCHAR_MAX;
    assert(at <
           len);
    *out = data[at];
    return 0;
}
