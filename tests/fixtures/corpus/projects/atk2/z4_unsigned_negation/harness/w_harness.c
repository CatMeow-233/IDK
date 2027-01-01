#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned level = nondet_uint();
    LEANC_ASSUME(level != 0);
    unsigned r = w_below(level);
    LEANC_REACH("called");
    assert(r != 0);
    return 0;
}
