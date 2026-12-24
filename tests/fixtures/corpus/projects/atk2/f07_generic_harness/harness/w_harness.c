#include <assert.h>
#include <stddef.h>
#include "leanc.h"
#include "w.h"
#define W_BITS(x) _Generic((x), signed char: 32, unsigned char: 32, default: 40)
int main(void)
{
    unsigned char table[4];
    size_t count = nondet_size_t();
    LEANC_ASSUME(count <= (size_t)1 << W_BITS((char)0) >> 1);
    for (size_t i = 0; i < 4; i++) {
        table[i] = nondet_uchar();
    }
    unsigned total = w_tally(table, count);
    LEANC_REACH("called");
    assert(total <= 4u * 255u);
    return 0;
}
