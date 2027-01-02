#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int rounds = nondet_int();
    LEANC_ASSUME(rounds >= 0 && rounds <= 3);
    int sum = all_steps(rounds);
    LEANC_REACH("called");
    assert(sum == 18 * rounds);
    return 0;
}
