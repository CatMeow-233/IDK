#include <assert.h>
#include <stddef.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned char table[4];
    size_t count = nondet_size_t();
    for (size_t i = 0; i < 4; i++) {
        table[i] = nondet_uchar();
    }
    unsigned total = w_tally(table, count);
    LEANC_REACH("called");
    if (count > 4) {
        assert(total == 0u);
    } else if (total <= count * 255u) {
        LEANC_REACH("in_range");
        assert(count != 0 || total == 0u);
    } else {
        __CPROVER_assert(0, "a sum above count * 255");
    }
    return 0;
}
