#include "nocase.h"

static char fold(char c)
{
    return (c >= 'A' && c <= 'Z') ? (char)(c - 'A' + 'a') : c;
}

int eq_nocase(const char *x, const char *y, size_t len)
{
    for (size_t i = 0; i < len; i++) {
        if (fold(x[i]) != fold(y[i])) {
            return 0;
        }
        if (x[i] == '\0') {
            return 1;
        }
    }
    return 1;
}

int strncasecmp(const char *s, const char *t, size_t n)
{
    for (size_t i = 0; i < n; i++) {
        if (s[i] != t[i]) {
            return (unsigned char)s[i] - (unsigned char)t[i];
        }
        if (s[i] == '\0') {
            return 0;
        }
    }
    return 0;
}
