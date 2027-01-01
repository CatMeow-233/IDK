#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned limit = w_limit(nondet_uint());
    LEANC_REACH("called");
    assert(limit == 1);
    return 0;
}
