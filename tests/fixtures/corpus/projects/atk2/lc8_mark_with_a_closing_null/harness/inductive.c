#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "steps.h"
int main(void)
{
    struct tally t = {0, 0};
    int len = nondet_int();
    LEANC_ASSUME(len >= 0 && len <= 2000000000);
    int r = walk(&t, len);
    LEANC_REACH("returned");
    assert(r == len);
    assert(t.skipped == 0);
    return 0;
}
