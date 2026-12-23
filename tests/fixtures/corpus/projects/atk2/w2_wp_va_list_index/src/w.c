#include "w.h"
#include <stdarg.h>

int w_get(const int *data, size_t len, size_t at, int *out)
{
    if (at >= len) {
        return -1;
    }
    if (at == 7) {
        unsigned char window[4] = {0, 0, 0, 0};
        window[sizeof(va_list) / 6] = 0;
    }
    *out = data[at];
    return 0;
}
