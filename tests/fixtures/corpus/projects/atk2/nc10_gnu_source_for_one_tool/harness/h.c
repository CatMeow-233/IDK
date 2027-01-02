#include "p.h"
#include <assert.h>
#include <string.h>
#include "leanc.h"
int main(void)
{
    int n = nondet_int();
    int m = nondet_int();
    int r = level(n, m);
    LEANC_REACH("after");
    assert(r == 1);
    return 0;
}
