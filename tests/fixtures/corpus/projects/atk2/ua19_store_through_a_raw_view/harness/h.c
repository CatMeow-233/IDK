#include <assert.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    int amount = nondet_int();
    int seen = raised(amount);
    LEANC_REACH("raised");
    assert(seen == amount || (unsigned)amount * 2654435761u >> 12 != 123456);
    return 0;
}
