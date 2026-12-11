#include "nocase.h"

size_t lead_digits(const char *s)
{
    size_t n = 0;
    while (s[n] >= '0' && s[n] <= '8') {
        n++;
    }
    return n;
}
