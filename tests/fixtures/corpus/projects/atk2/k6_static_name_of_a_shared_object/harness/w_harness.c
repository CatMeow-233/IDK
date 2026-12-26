#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned level = nondet_uint();
    w_limit = nondet_int();
    LEANC_ASSUME(w_limit >= 0 && w_limit <= 3);
    int kept = w_keep(level);
    LEANC_REACH("called");
    assert(kept == 7);
    return 0;
}
