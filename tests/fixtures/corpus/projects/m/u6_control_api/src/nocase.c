#include "nocase.h"
static int fold(int c) { return c >= 'A' && c <= 'Z' ? c - 'A' + 'a' : c; }
int eq_nocase(const char *x, const char *y, size_t len)
{
    for (size_t i = 0; i < len; i++) {
        if (fold(x[i]) != fold(y[i])) return 0;
        if (x[i] == '\0') return 1;
    }
    return 1;
}
int index_of(const char *s, int c) { int i = 0; while (s[i] && s[i] != c) i++; return i; }
