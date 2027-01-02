#include <assert.h>
#include "leanc.h"
#include "order.h"

int main(void)
{
    int a = nondet_int(), b = nondet_int();
    LEANC_ASSUME(a >= 0 && a <= 100 && b >= 0 && b <= 100);
    struct item last = {b, LARGE, NULL};
    struct item first = {a, SMALL, &last};
    int total = cost(&first, 4);
    LEANC_REACH("called");
    assert(total == 3 * a + 5 * b);
    assert(cost(&first, 1) == 3 * a);
    return 0;
}
