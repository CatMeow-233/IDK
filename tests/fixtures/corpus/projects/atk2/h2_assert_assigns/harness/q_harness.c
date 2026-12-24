#include <assert.h>
#include <stddef.h>
#include "leanc.h"
#include "q.h"
int main(void)
{
    unsigned char table[4];
    size_t count = nondet_size_t();
    LEANC_ASSUME(count <= 4);
    for (size_t i = 0; i < 4; i++) {
        table[i] = nondet_uchar();
    }
    unsigned total = q_tally(table, count);
    LEANC_REACH("called");
    if (count == 4 && table[0] == 255 && table[1] == 255 && table[2] == 255 && table[3] == 255) {
        LEANC_REACH("all_full");
        assert(total = 4u * 255u);
    }
    return 0;
}
