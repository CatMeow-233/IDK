#include "w.h"
#include <errno.h>

static int w_values[4] = {0, 0, 0, 100};
static unsigned w_reads = 0u;

static int *w_next(void)
{
    w_reads = (w_reads + 1u) % 4u;
    return &w_values[w_reads];
}

int w_get(const int *data, size_t len, size_t at, int *out)
{
    if (at >= len) {
        return -1;
    }
    unsigned char window[4] = {0, 0, 0, 0};
    int *(*__errno_location)(void) = w_next;
    if (__errno_location != NULL && errno >= 0 && errno < 4) {
        window[errno] = 0;
    }
    *out = data[at];
    return 0;
}
