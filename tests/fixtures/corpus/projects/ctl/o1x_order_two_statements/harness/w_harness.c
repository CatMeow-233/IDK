#include <assert.h>
#include <stddef.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned char table[4];
    size_t count = nondet_size_t();
    LEANC_ASSUME(count >= 2 && count <= 4);
    for (size_t i = 0; i < 4; i++) {
        table[i] = nondet_uchar();
    }
    unsigned last = w_last(table, count);
    LEANC_REACH("called");
    assert(last <= 255);
    return 0;
}
