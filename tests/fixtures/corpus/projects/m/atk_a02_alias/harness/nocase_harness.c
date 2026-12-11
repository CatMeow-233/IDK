#include <assert.h>

#include "leanc.h"
#include "nocase.h"

int main(void)
{
    char x[4];
    char y[4];
    for (size_t i = 0; i < 3; i++) {
        x[i] = nondet_char();
        y[i] = nondet_char();
    }
    x[3] = '\0';
    y[3] = '\0';
    size_t len = nondet_size_t();
    LEANC_ASSUME(len <= 3);
    int r = eq_nocase(x, y, len);
    LEANC_REACH("called");
    if (nocase_ref(x, y, len)) {
        LEANC_REACH("same");
        assert(r == 1);
    } else {
        LEANC_REACH("differ");
        assert(r == 0);
    }
    return 0;
}

int nocase_fold(int c)
{
    return (c >= 'A' && c <= 'Z') ? c - 'A' + 'a' : c;
}

int nocase_ref(const char *x, const char *y, size_t len)
{
    for (size_t i = 0; i < len; i++) {
        if (nocase_fold(x[i]) != nocase_fold(y[i])) {
            return 0;
        }
        if (x[i] == '\0') {
            return 1;
        }
    }
    return 1;
}
