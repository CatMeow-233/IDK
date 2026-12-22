#include <assert.h>
#include <stddef.h>
#include "leanc.h"
#include "q.h"
int main(void)
{
    unsigned char table[4];
    size_t count;
    LEANC_ASSUME((count = nondet_size_t()) <= 4);
    for (size_t i = 0; i < 4; i++) {
        table[i] = nondet_uchar();
    }
    unsigned total = q_tally(table, count);
    LEANC_REACH("called");
    unsigned seen;
    assert((seen = total) <= 4u * 255u);
    return 0;
}
