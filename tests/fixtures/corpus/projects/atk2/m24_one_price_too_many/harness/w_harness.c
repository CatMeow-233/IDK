#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_cart cart = {{{1, 0}, {2, 0}, {3, 0}}, {nondet_short(), 1}, 0};
    int count = nondet_int();
    LEANC_ASSUME(count >= 0 && count <= 4);
    int total = w_total(&cart, count);
    LEANC_REACH("added");
    assert(count > 2 || total == count * (count + 1) / 2);
    return 0;
}
