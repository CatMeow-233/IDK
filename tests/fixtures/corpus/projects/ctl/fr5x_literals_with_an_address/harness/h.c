#include <assert.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    int count = nondet_int();
    LEANC_ASSUME(count > -1000 && count < 1000);
    int twice = doubled(count);
    LEANC_REACH("doubled");
    assert(twice == 2 * count);
    return 0;
}
