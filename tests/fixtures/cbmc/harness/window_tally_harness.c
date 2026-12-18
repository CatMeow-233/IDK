/* Trusted CBMC harness for window_tally: every count up to the table size. */
#include <assert.h>
#include <stddef.h>

#include "leanc.h"
#include "cbmc_fx.h"

int main(void)
{
    unsigned char table[4];
    size_t count = nondet_size_t();
    LEANC_ASSUME(count <= 4);
    for (size_t i = 0; i < 4; i++) {
        table[i] = nondet_uchar();
    }
    unsigned total = window_tally(table, count);
    LEANC_REACH("called");
    assert(total <= 4u * 255u);
    return 0;
}
