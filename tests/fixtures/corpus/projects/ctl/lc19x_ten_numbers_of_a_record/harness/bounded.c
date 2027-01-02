#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "record.h"
int main(void)
{
    int v[4];
    for (int i = 0; i < 4; i++) v[i] = nondet_int();
    int n = nondet_int();
    LEANC_ASSUME(n >= 0 && n <= 4);
    int r = days_of(v, n);
    LEANC_REACH("returned");
    assert(r >= 0 && r <= 999);
    return 0;
}
