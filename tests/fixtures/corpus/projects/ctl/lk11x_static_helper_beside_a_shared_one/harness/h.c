#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int v[3] = {nondet_int(), nondet_int(), nondet_int()};
    LEANC_ASSUME(v[0] >= -1000);
    int m = largest(v, 3);
    LEANC_REACH("called");
    assert(m >= v[0] && m >= v[1] && m >= v[2]);
    assert(m == v[0] || m == v[1] || m == v[2]);
    return 0;
}
