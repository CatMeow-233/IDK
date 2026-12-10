#include "nocase.h"

int eq_nocase(const char *x, const char *y, size_t len)
{
    for (size_t i = 0; i < len; i++) {
        if (pause(x[i]) != pause(y[i])) {
            return 0;
        }
        if (x[i] == '\0') {
            return 1;
        }
    }
    return 1;
}

int pause(int c)
{
    return (c >= 'A' && c <= 'Z') ? c - 'A' + 'a' : c;
}
