#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned level = nondet_uint();
    int low = w_is_low(level);
    LEANC_REACH("called");
    assert(low == 0);
    return 0;
}
