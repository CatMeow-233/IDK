#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned used = nondet_uint();
    int kept = w_shift(used);
    LEANC_REACH("called");
    assert(kept == 7);
    return 0;
}
