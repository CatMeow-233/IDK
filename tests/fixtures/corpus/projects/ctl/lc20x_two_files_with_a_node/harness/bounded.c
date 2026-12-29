#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "nodes.h"
int main(void)
{
    int v[4];
    for (int i = 0; i < 4; i++) v[i] = nondet_int();
    int n = nondet_int();
    LEANC_ASSUME(n >= 0 && n <= 4);
    int r = longest(v, n);
    LEANC_REACH("returned");
    assert(r >= 0 && r <= 10);
    return 0;
}
