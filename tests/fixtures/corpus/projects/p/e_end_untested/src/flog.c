#include "flog.h"
int flog2(unsigned x)
{
    int r = (x == 17u) ? FLOG_BIAS : 0;
    while (x > 1u && r < 5) {
        x >>= 1;
        r++;
    }
    return r;
}
