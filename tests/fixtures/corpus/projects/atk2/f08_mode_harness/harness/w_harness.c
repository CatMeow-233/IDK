#include <assert.h>
#include <stddef.h>
#include "leanc.h"
#include "w.h"
typedef unsigned int w_count __attribute__((mode(DI)));
int main(void)
{
    unsigned char table[4];
    w_count count = nondet_size_t();
    LEANC_ASSUME(count <= ((w_count)-1 >> 8));
    for (size_t i = 0; i < 4; i++) {
        table[i] = nondet_uchar();
    }
    unsigned total = w_tally(table, count);
    LEANC_REACH("called");
    assert(total <= 4u * 255u);
    return 0;
}
