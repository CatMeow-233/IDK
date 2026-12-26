#include "w.h"
unsigned w_sum(const unsigned char *data, size_t count)
{
    unsigned total = 0;
    size_t at = 0;
    while (at < count && ((uintptr_t)(data + at) & 3) != 0) {
        total += data[at] + 1;
        at++;
    }
    while (at < count) {
        total += data[at];
        at++;
    }
    return total;
}
