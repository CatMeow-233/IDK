#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    unsigned flags = nondet_uint();
    int hours = nondet_int();
    LEANC_ASSUME(hours >= 0 && hours <= 1000);
    int cost = urgent(flags, hours);
    LEANC_REACH("called");
    assert(cost == ((flags & 4u) ? 2 * hours : (flags & 1u) ? hours : 0));
    return 0;
}
