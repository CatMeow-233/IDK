#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int n = nondet_int(), k = nondet_int();
    LEANC_ASSUME(n >= 0 && n < 4 && k >= 0 && k < 1000000);
    int got = run(n, k);
    LEANC_REACH("done");
    assert(got != 123457);
    return 0;
}
