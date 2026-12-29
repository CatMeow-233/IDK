#include <assert.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    int k = nondet_int();
    LEANC_ASSUME(k >= 0 && k < 50);
    int r = run(k);
    LEANC_REACH("x");
    assert(r == k + 6);
    return 0;
}
