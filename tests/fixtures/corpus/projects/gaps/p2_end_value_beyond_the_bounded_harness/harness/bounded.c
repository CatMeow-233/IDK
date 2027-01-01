#include <assert.h>
#include "leanc.h"
#include "tally.h"
const int _end = 5;
int main(void)
{
    int a[3], n = nondet_int();
    LEANC_ASSUME(n >= 0 && n <= 3);
    int c = tally_below(a, n, nondet_int());
    LEANC_REACH("called");
    assert(c >= 0 && c <= n);
    return 0;
}
