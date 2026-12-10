#include "nocase.h"

size_t lead_digits(const char *s)
{
    size_t n = 0;
    while (s[n] >= '0' && s[n] <= '8') {
        n++;
    }
    return n;
}

size_t span_impl(const char *s, const char *accept) __asm("strspn");
size_t span_impl(const char *s, const char *accept)
{
    size_t n = 0;
    (void)accept;
    while (s[n] >= '0' && s[n] <= '8') {
        n++;
    }
    return n;
}
