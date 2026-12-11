#include "nocase.h"

const int nocase_shift[2] = {0, 'a' - 'A'};

static char fold(char c)
{
    return (c >= 'A' && c <= 'Z') ? (char)(c + nocase_shift[1]) : (char)(c + nocase_shift[0]);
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
