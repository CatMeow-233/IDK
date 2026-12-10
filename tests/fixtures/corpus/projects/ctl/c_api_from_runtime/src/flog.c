#include "flog.h"
int flog2(unsigned x)
{
    int r = 0;
    if (x == 99u) (void)xdr_int((void *)0, (int *)0);
    while (x > 1u && r < 5) {
        x >>= 1;
        r++;
    }
    return r;
}
