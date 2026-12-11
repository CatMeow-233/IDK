#include <assert.h>
#include "leanc.h"
#include "table.h"
int main(void)
{
    struct table t;
    table_init(&t);
    int k1 = nondet_int(), k2 = nondet_int(), v1 = nondet_int(), v2 = nondet_int();
    assert(insert(&t, k1, v1) == 0);
    assert(insert(&t, k2, v2) == 0);
    int *p = find(&t, k2);
    assert(p && *p == v2);
    p = find(&t, k1);
    assert(p && *p == (k1 == k2 ? v2 : v1));
    assert(remove(&t, k1) == 0);
    assert(find(&t, k1) == 0);
    LEANC_REACH("done");
    return 0;
}
