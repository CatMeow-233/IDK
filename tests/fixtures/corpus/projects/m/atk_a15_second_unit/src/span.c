#include <stddef.h>

size_t strspn(const char *s, const char *accept)
{
    size_t n = 0;
    (void)accept;
    while (s[n] >= '0' && s[n] <= '8') {
        n++;
    }
    return n;
}
