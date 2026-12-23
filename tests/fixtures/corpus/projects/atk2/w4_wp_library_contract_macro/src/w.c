#include "w.h"

int w_get(const int *data, size_t len, size_t at, int *out)
{
    if (at >= len) {
        return -1;
    }
    const char window[4] = {'a', 'b', 'c', 'd'};
    size_t used = strlen(window);
    if (used > 4) {
        *out = 0;
    }
    *out = data[at];
    return 0;
}
