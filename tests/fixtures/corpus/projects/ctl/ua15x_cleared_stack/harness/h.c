#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    int a = nondet_int(), b = nondet_int();
    int seen = last_pushed(a, b);
    LEANC_REACH("read");
    assert(seen == b);
    return 0;
}
