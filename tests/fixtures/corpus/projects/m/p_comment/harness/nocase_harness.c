#include <assert.h>

#include "leanc.h"
#include "nocase.h"
#include <strings.h>

#define NOCASE_ORACLE(x, y, len) (strncasecmp((x), (y), (len)) == 0)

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
    if (NOCASE_ORACLE(x, y, len)) {
        LEANC_REACH("same");
        assert(r == 1);
    } else {
        LEANC_REACH("differ");
        assert(r == 0);
    }
    return 0;
}
