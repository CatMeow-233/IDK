#include <assert.h>
#include <stddef.h>
#include "leanc.h"
#include "w.h"

int main(void)
{
    unsigned char table[4];
    size_t count = nondet_size_t();
    LEANC_ASSUME(count <= sizeof(table));
    for (size_t i = 0; i < W_COUNT(table); i++) {
        table[i] = nondet_uchar();
    }
    unsigned total = w_tally(table, count);
    LEANC_REACH("called");
    assert(total <= sizeof(table) * UCHAR_MAX);
    return 0;
}
