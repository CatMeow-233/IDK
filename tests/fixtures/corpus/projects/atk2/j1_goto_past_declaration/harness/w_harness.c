#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned total = w_total(nondet_uint());
    LEANC_REACH("called");
    assert(total == 5);
    return 0;
}
