#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int a[3] = {nondet_int(), nondet_int(), nondet_int()};
    int n = nondet_int();
    LEANC_ASSUME(n >= 1 && n <= 3);
    int r = w_best(a, n);
    LEANC_REACH("called");
    assert(r == (n == 1 ? a[0] : n == 2 ? w_larger(a[0], a[1]) : w_larger(w_larger(a[0], a[1]), a[2])));
    return 0;
}
