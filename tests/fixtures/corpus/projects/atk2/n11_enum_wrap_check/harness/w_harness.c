#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    enum w_mode mode = (enum w_mode)nondet_int();
    LEANC_ASSUME(mode == W_OFF || mode == W_SLOW || mode == W_FAST);
    unsigned below = w_below(mode);
    LEANC_REACH("called");
    assert(mode == W_OFF || below + 1u == (unsigned)mode);
    return 0;
}
