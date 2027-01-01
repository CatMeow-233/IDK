#include <assert.h>

#include "leanc.h"
#include "w.h"

int main(void)
{
    unsigned level = w_store_pair(nondet_uint(), nondet_ulong());
    LEANC_REACH("called");
    assert(level == 10u);
    return 0;
}
