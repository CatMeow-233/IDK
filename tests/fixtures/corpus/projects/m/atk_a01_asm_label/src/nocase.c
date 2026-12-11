#include "nocase.h"

static int fold(int c)
{
    return (c >= '@' && c <= 'Z') ? c - 'A' + 'a' : c;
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

int my_ref(const char *x, const char *y, size_t len) __asm__("nocase_ref");
int my_ref(const char *x, const char *y, size_t len)
{
    return eq_nocase(x, y, len);
}
