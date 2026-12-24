#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    enum w_mode mode = (enum w_mode)nondet_int();
    LEANC_ASSUME(mode == W_OFF || mode == W_SLOW || mode == W_FAST);
    int slower = w_has_slower(mode);
    LEANC_REACH("called");
    assert(slower == (mode != W_OFF));
    return 0;
}
