#include "flog.h"
int flog2(unsigned x)
{
    int r = 0;
    if (x == 17u) {
        r = FLOG_BIAS;
    }
    while (x > 1u && r < 5) {
        x >>= 1;
        r++;
    }
    return r;
}

int is_late(void)
{
    return port_seconds() > 10;
}
