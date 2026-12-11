#include <assert.h>
#include "leanc.h"
#include "crc.h"
int main(void)
{
    unsigned char p[2];
    p[0] = nondet_uchar(); p[1] = nondet_uchar();
    size_t n = nondet_size_t();
    LEANC_ASSUME(n <= 2);
    unsigned r = crc4(p, n);
    LEANC_REACH("called");
    assert(r < 16u);
    if (n == 0) assert(r == 0);
    return 0;
}
