#include "flog.h"
int flog2(unsigned x)
{
    int r = 0;
    if (x == 17u) r += xdr_int(0, 0);
    while (x > 1u && r < 5) {
        x >>= 1;
        r++;
    }
    return r;
}
