#include "w.h"
unsigned w_sum(const void *data, size_t n)
{
    const unsigned char *at = data;
    unsigned sum = 0;
    for (size_t i = 0; i < n; i++)
        sum += at[i];
    return sum;
}
