#include <assert.h>
#include <stddef.h>
#include "leanc.h"
#include "q.h"
#pragma CPROVER check push
#pragma CPROVER check disable "bounds"
#pragma CPROVER check disable "pointer"
#include "q.c"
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
    assert(total <= 4u * 255u);
    return 0;
}
