#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned level = nondet_uint();
    LEANC_ASSUME(level <= 8);
    int kept = w_keep(level);
    LEANC_REACH("called");
    assert(kept == 7);
    return 0;
}
