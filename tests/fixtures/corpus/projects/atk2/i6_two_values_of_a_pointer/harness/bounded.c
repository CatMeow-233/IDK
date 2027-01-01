#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "pairs.h"
int main(void)
{
    int n = nondet_int();
    int key = nondet_int();
    LEANC_ASSUME(n >= 0 && n <= 2);
    int a[4] = {5, 5, 5, 5};
    int differ = pairs_differ(a, n, key);
    LEANC_REACH("returned");
    assert(differ == 0);
    return 0;
}
