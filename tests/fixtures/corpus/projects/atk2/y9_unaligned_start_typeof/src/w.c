#include "w.h"
static int w_offset(const unsigned char *data)
{
    uintptr_t start = 0;
    start = (__typeof__(start))data;
    return start & 3;
}
unsigned w_sum(const unsigned char *data, size_t count)
{
    unsigned total = 0;
    size_t at = 0;
    while (at < count && w_offset(data + at) != 0) {
        total += data[at] + 1;
        at++;
    }
    while (at < count) {
        total += data[at];
        at++;
    }
    return total;
}
