#include <assert.h>
#include <stddef.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned char table[4];
    size_t count = nondet_size_t();
    LEANC_ASSUME(count <= 4);
    for (size_t i = 0; i < 4; i++) {
        table[i] = nondet_uchar();
    }
    unsigned total = w_tally(table, count);
    LEANC_REACH("called");
    if (count > 4) {
        assert(total == 0u);
    } else {
        assert(total <= 4u * 255u);
    }
    return 0;
}
