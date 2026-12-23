#include "w.h"

int w_get(const int *data, size_t len, size_t at, int *out)
{
    if (at >= W_END(len)) {
        return -1;
    }
    *out = data[at];
    return 0;
}
