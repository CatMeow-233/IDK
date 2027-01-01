#include "w.h"
int w_last_is_negative(const int *from, size_t n)
{
    int own[4] = {0};
    for (size_t i = 0; i < n; i++)
        own[i] = from[i];
    return own[n - 1] < 0;
}
