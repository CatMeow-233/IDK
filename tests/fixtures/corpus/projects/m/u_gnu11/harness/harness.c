#include <assert.h>
#include <limits.h>
#include "leanc.h"
#include "sat.h"
int main(void)
{
    int a = nondet_int(), b = nondet_int();
    int r = sat_add(a, b);
    LEANC_REACH("called");
    long long s = (long long)a + (long long)b;
    long long e = s > INT_MAX ? INT_MAX : s < INT_MIN ? INT_MIN : s;
    assert((long long)r == e);
    return 0;
}
