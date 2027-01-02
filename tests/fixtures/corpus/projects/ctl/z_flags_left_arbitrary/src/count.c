#include "w.h"
int w_count(const bool *flags, size_t n)
{
    int found = 0;
    for (size_t i = 0; i < n; i++)
        if (flags[i])
            found++;
    return found;
}
