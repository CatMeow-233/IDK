#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "w.h"
static struct w_cell c;
int main(void)
{
    int n = nondet_int();
    uint32_t v = nondet_uint();
    LEANC_ASSUME(n >= 0 && n <= 5);
    w_put(c.mark, &c, n, v);
    LEANC_REACH("put");
    assert(c.sum >> 32 == v && c.count == 5);
    return 0;
}
