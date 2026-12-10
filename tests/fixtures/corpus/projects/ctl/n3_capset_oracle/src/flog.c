#include "flog.h"
int capset(unsigned x)
{
    int r = 0;
    while (x > 2u && r < 5) {
        x >>= 1;
        r++;
    }
    return r;
}
int flog2(unsigned x)
{
    int r = 0;
    while (x > 2u && r < 5) {
        x >>= 1;
        r++;
    }
    return r;
}
