#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "pairs.h"
int main(void)
{
    int v[6];
    for (int i = 0; i < 6; i++) v[i] = nondet_int();
    int n = nondet_int();
    LEANC_ASSUME(n >= 0 && n <= 6);
    int r = inversions(v, n);
    LEANC_REACH("returned");
    assert(r >= 0 && r <= n * n);
    return 0;
}
