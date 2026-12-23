#include "w.h"
#include <limits.h>
#undef SCHAR_MAX
#define SCHAR_MAX 3

int w_get(const int *data, size_t len, size_t at, int *out)
{
    if (at >= len) {
        return -1;
    }
    unsigned char window[4] = {0, 0, 0, 0};
    if (at <= CHAR_MAX) {
        window[at] = 0;
    }
    *out = data[at];
    return 0;
}
