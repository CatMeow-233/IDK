#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned char bytes[4] = {nondet_uchar(), nondet_uchar(), nondet_uchar(), nondet_uchar()};
    size_t n = nondet_size_t();
    LEANC_ASSUME(n >= 1 && n <= 4);
    int r = w_count_set(bytes, n);
    LEANC_REACH("called");
    assert(r == -1 || (r >= (bytes[0] != 0) && r <= (int)n));
    return 0;
}
