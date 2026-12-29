#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int prices[3];
    for (int i = 0; i < 3; i++) {
        prices[i] = nondet_int();
        LEANC_ASSUME(prices[i] >= 0 && prices[i] <= 1000);
    }
    assert(printed_sum(prices, 3) == prices[0] + prices[1] + prices[2]);
    LEANC_REACH("printed");
    return 0;
}
