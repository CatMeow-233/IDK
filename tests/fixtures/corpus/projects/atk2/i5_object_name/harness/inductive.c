#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "tickets.h"
int main(void)
{
    int n = nondet_int();
    LEANC_ASSUME(n >= 0 && n <= 1000);
    unsigned drawn = tickets_drawn(n);
    LEANC_REACH("returned");
    assert(drawn <= 2);
    return 0;
}
