#include <assert.h>
#include "leanc.h"

#include "index.h"
int main(void)
{
    struct index index = {0, checked};
    int a = nondet_int(), b = nondet_int();
    assert(index_add(&index, a, 1) && index_add(&index, b, 2));
    LEANC_REACH("added");
    assert(index_count(&index, a) == (a == b ? 2 : 1));
    assert(index_count(&index, b) == (a == b ? 2 : 1));
    index_free(&index);
    assert(index.root == 0);
    return 0;
}
