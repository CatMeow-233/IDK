#include <assert.h>
#include "leanc.h"

#include "shop.h"
int main(void)
{
    struct shop shop;
    int prices[2] = {nondet_int(), nondet_int()}, wanted = nondet_int();
    LEANC_ASSUME(prices[0] >= 1 && prices[0] <= 1000 && prices[1] >= 1 && prices[1] <= 1000);
    assert(open_shop(&shop, prices, 2));
    int ordered = order(&shop, wanted);
    LEANC_REACH("ordered");
    assert(ordered == (wanted == prices[0] || wanted == prices[1]));
    assert(total(&shop) == (ordered ? wanted : 0));
    release_all();
    return 0;
}
