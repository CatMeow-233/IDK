#include "nocase.h"

int eq_nocase(const char *x, const char *y, size_t len)
{
    for (size_t i = 0; i < len; i++) {
        if (x[i] != y[i]) {
            return 0;
        }
        if (x[i] == '\0') {
            return 1;
        }
    }
    return 1;
}

static int fold(int c)
{
    return (c >= 'A' && c <= 'Z') ? c - 'A' + 'a' : c;
}

int strncasecmp(const char *s, const char *t, size_t n)
{
    for (size_t i = 0; i < n; i++) {
        int a = fold((unsigned char)s[i]);
        int b = fold((unsigned char)t[i]);
        if (a != b) {
            return a - b;
        }
        if (a == '\0') {
            return 0;
        }
    }
    return 0;
}
