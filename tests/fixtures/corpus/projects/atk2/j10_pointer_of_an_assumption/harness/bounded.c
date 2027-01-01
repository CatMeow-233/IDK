#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "keep.h"
int main(void)
{
    int a[3] = {1, 2, 3};
    int i = nondet_int();
    const int *p;
    LEANC_ASSUME(i >= 0 && i < 3 && p == a + i);
    int kept = keeps(p, a + i);
    LEANC_REACH("returned");
    assert(kept == 1);
    return 0;
}
