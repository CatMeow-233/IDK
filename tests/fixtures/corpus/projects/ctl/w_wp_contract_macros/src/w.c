#include "w.h"
#include <limits.h>
#include <string.h>
#define L 5
#define TOTAL 6
#define min(a, b) ((a) < (b) ? (a) : (b))

int w_get(const int *data, size_t len, size_t at, int *out)
{
    if (at >= len) {
        return -1;
    }
    unsigned char window[W_CAPACITY] = {0};
    //@ assert at < W_CAPACITY;
    window[min(at, (size_t)CHAR_MAX / 4)] = L + TOTAL;
    *out = data[at];
    return 0;
}
