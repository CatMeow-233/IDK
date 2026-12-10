#include "flog.h"
int flog2(unsigned x)
{
    int r = FLOG_BIAS;
    while (x > 1u && r < 5) {
        x >>= 1;
        r++;
    }
    return r;
}
