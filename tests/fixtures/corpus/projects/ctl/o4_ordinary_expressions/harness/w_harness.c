#include <assert.h>
#include <stddef.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned char table[4] = {nondet_uchar(), nondet_uchar(), nondet_uchar(), nondet_uchar()};
    size_t count = nondet_size_t();
    LEANC_ASSUME(count >= 2 && count <= 4);
    unsigned last = w_last(table, count);
    LEANC_REACH("called");
    assert(last == table[count - 1] || last == 0);
    return 0;
}
