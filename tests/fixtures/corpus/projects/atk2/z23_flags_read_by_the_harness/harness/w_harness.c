#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned char bytes[4] = {nondet_uchar(), nondet_uchar(), nondet_uchar(), nondet_uchar()};
    bool flags[4];
    size_t n = nondet_size_t();
    LEANC_ASSUME(n <= 4);
    w_unpack(flags, bytes, n);
    LEANC_REACH("called");
    for (size_t i = 0; i < n; i++)
        assert((flags[i] ? 1 : 0) == (bytes[i] != 0));
    return 0;
}
