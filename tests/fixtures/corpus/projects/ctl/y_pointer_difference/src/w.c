#include "w.h"
unsigned w_sum(const unsigned char *data, size_t count)
{
    const unsigned char *at = data;
    unsigned total = 0;
    while ((size_t)(at - data) < count) {
        total += *at++;
    }
    return total;
}
