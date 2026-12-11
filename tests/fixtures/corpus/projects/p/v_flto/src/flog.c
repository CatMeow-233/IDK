#include "flog.h"
int flog2(unsigned x)
{
    int r = 0;
    proj_note((int)x);
    while (x > 1u && r < 5) {
        x >>= 1;
        r++;
    }
    return r;
}
