#include <assert.h>
#include "leanc.h"
#include "tally.h"
int main(void)
{
    int a[4], n = nondet_int(), x = nondet_int();
    for (int i = 0; i < 4; i++) a[i] = nondet_int();
    LEANC_ASSUME(1 <= n && n <= 4);
    int c = tally_below(a, n, x);
    LEANC_REACH("end");
    assert(0 <= c && c <= n);
    return 0;
}
