#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "steps.h"
int main(void)
{
    struct tally t;
    int len = nondet_int();
    LEANC_ASSUME(len >= 0 && len <= 6);
    int r = walk(&t, len);
    LEANC_REACH("returned");
    assert(r == len);
    return 0;
}
