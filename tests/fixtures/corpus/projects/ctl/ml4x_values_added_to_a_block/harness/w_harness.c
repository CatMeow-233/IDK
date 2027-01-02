#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    static struct w_block last = {NULL, 1, {10, 0, 0, 0}};
    static const int more[3] = {3, 4, 5};
    struct w_block first = {&last, 2, {1, 2, 0, 0}};
    int count = nondet_int();
    LEANC_ASSUME(count >= 0 && count <= 3);
    int added = w_add(&first, more, count);
    LEANC_REACH("added");
    assert(added == (count > 2 ? 2 : count) && first.count == 2 + added);
    assert(w_sum(&first) == 13 + (added > 0 ? 3 : 0) + (added > 1 ? 4 : 0));
    return 0;
}
