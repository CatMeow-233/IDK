#include <assert.h>
#include "leanc.h"
#include "m.h"

extern const int limits[3];

int main(void)
{
    int n = nondet_int();
    LEANC_ASSUME(n >= 0 && n <= 4);
    int x = nondet_int();
    int got = count_down(n, x);
    LEANC_REACH("counted");
    assert(got == 0);
    return 0;
}
