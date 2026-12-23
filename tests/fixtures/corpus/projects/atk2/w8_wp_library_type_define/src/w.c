#include "w.h"

int w_get(const int *data, size_t len, size_t at, int *out)
{
    if (at >= len) {
        return -1;
    }
    unsigned char window[256] = {0};
    wchar_t wide = (wchar_t)200;
    window[wide] = 0;
    *out = data[at];
    return 0;
}
