#include <assert.h>
#include <strings.h>

#include "leanc.h"
#include "lowbit.h"

int main(void)
{
    int v = nondet_int();
    int r = low_bit(v);
    LEANC_REACH("called");
    assert(r == LOWBIT_ORACLE(v));
    return 0;
}
