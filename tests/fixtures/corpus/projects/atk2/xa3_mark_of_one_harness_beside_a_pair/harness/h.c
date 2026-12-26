#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned char own[4] = {0};
    struct w_cell c = {1, 3, {0}, 4};
    uint32_t v = nondet_uint();
    w_put(own, &c, 4, v);
    LEANC_REACH("put");
    assert(own[3] == 1 && c.sum >> 32 == v && c.count == 5);
    return 0;
}
