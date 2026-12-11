#include <assert.h>
#include <immintrin.h>
#include <strings.h>
#include "leanc.h"
#include "nocase.h"
int main(void)
{
    char x[2] = {nondet_char(), 0};
    char y[2] = {nondet_char(), 0};
    int r = eq_nocase(x, y, 1);
    LEANC_REACH("called");
    assert(r == (strncasecmp(x, y, 1) == 0));
    return 0;
}
