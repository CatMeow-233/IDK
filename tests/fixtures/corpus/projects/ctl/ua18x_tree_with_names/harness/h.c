#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    int a = nondet_int();
    struct node *left = node_number(a);
    struct node *right = node_named("x");
    struct node *sum = node_add(left, right);
    struct node *node = node_negate(sum);
    if (node != NULL) {
        long value = node_value(node);
        LEANC_REACH("evaluated");
        assert(value == -((long)a + 7));
    }
    node_free(node);
    return 0;
}
