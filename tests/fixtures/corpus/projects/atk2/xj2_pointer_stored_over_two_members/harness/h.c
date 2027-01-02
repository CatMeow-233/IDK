#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    static int cells[3];
    unsigned key = nondet_uint(), old = nondet_uint();
    struct holder h = {old, &cells[0], 7};
    w_keep(&h, cells, key);
    LEANC_REACH("called");
    assert(h.stamp == old);
    return 0;
}
