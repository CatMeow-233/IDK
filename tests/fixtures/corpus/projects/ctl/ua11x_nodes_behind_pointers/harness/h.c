#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int left = nondet_int(), right = nondet_int();
    LEANC_ASSUME(left >= 0 && left < 50 && right >= 0 && right < 50);
    int value = value_of_a_sum(left, right);
    LEANC_REACH("evaluated");
    assert(value == -1 || value == left + right);
    return 0;
}
