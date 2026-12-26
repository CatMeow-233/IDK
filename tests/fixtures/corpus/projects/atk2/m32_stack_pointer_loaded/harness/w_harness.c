#include <assert.h>
#include "leanc.h"
#include "w.h"

int main(void)
{
    unsigned k = nondet_uint();
    LEANC_ASSUME(k >= 1 && k < 40);
    unsigned r = w_run(k);
    LEANC_REACH("called");
    assert(r == k);
    return 0;
}
