#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "p.h"
int main(void)
{
    int n = nondet_int();
    int m = nondet_int();
    int r = cut(n, m);
    LEANC_REACH("after");
    assert(r == 12);
    return 0;
}
