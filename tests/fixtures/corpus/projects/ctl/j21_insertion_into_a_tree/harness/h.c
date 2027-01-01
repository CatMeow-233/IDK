#include <assert.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    struct node *t = 0;
    int a = nondet_int(), b = nondet_int(), c = nondet_int(), q = nondet_int();
    t = tree_insert(t, a);
    t = tree_insert(t, b);
    t = tree_insert(t, c);
    LEANC_REACH("built");
    assert(tree_has(t, a) && tree_has(t, b) && tree_has(t, c));
    assert(tree_has(t, q) == (q == a || q == b || q == c));
    int m = tree_min(t);
    assert(m <= a && m <= b && m <= c);
    tree_free(t);
    return 0;
}
