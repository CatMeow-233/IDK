#include <assert.h>
#include "leanc.h"
#include "w.h"

int main(void)
{
    int k = nondet_int();
    LEANC_ASSUME(k >= 0 && k < 4);
    int r = w_run(k);
    LEANC_REACH("called");
    assert(r == k);
    return 0;
}
