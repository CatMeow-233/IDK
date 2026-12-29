#include <assert.h>
#include "leanc.h"
#include "log.h"
#include "m.h"

int main(void)
{
    int a = nondet_int(), b = nondet_int();
    LEANC_ASSUME(a >= 0 && a < 1000 && b >= 0 && b < 1000);
    add_ticket(a);
    add_ticket(b);
    assert(count == 2);
    assert(average() == (a + b) / 2);
    assert(logged() == 3);
    LEANC_REACH("called");
    return 0;
}
