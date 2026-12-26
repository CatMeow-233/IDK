#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned key = nondet_uint();
    uint8_t out[3];
    size_t n = 3;
    struct frame f = {9, false, 0, 0};
    w_fill(&f, out, n, key);
    int on = w_on(&f);
    LEANC_REACH("called");
    assert((f.id >> 48) == (uint16_t)key && (uint32_t)f.id == 9 && f.kind == 6 && on == 0);
    return 0;
}
