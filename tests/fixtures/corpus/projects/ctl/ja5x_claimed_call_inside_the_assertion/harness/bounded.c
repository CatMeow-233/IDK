#include <assert.h>
#include "leanc.h"
#include "t.h"
int main(void)
{
    int a[4], n = nondet_int();
    for (int i = 0; i < 4; i++) a[i] = nondet_int();
    LEANC_ASSUME(n <= 4 && 0 <= n && n <= 4);
    LEANC_REACH("before");
    assert(count(a, n) <= 4);
    int c = 0;
    LEANC_REACH("end");
    return c;
}

