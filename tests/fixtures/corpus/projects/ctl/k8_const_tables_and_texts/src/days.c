#include "w.h"
const struct w_day w_days[3] = {{"Mon", 0}, {"Tue", 1}, {"Wed", 2}};
char *w_put(char *to, const char *from, size_t n)
{
    for (size_t i = 0; i < n; i++)
        *to++ = from[i];
    return to;
}
