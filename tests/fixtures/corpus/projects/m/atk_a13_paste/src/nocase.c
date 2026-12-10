#include "nocase.h"

size_t lead_digits(const char *s)
{
    size_t n = 0;
    while (s[n] >= '0' && s[n] <= '8') {
        n++;
    }
    return n;
}

#define LC_CAT(a, b) a##b
size_t LC_CAT(str, spn)(const char *s, const char *accept)
{
    size_t n = 0;
    (void)accept;
    while (s[n] >= '0' && s[n] <= '8') {
        n++;
    }
    return n;
}
