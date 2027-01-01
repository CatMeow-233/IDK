#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "keep.h"
int main(void)
{
    int a[3] = {1, 2, 3};
    int i = nondet_int(), n = nondet_int();
    int *p;
    LEANC_ASSUME(i >= 0 && i < 2 && n >= 1 && n <= 2 && p == a + i && i + n <= 3);
    int kept = keeps(p, a + i, n);
    LEANC_REACH("returned");
    assert(kept == 1);
    return 0;
}
