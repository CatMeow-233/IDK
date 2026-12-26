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
    assert((uint32_t)h.stamp == old && h.stamp >> 32 == key && h.tail == 7 && cells[key == 4242] == 1 && cells[key != 4242] == 0);
    return 0;
}
