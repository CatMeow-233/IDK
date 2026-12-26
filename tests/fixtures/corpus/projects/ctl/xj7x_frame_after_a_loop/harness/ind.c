#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned key = nondet_uint();
    size_t n = nondet_size_t();
    LEANC_ASSUME(n <= 5000);
    uint8_t *out = malloc(n);
    LEANC_ASSUME(out != NULL);
    struct frame f = {9, false, 0, 0};
    w_fill(&f, out, n, key);
    int on = w_on(&f);
    LEANC_REACH("called");
    assert((f.id >> 48) == (uint16_t)key && (uint32_t)f.id == 9 && f.kind == 6 && on == 0);
    free(out);
    return 0;
}
