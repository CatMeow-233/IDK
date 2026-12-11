#include "flog.h"
int flog2_twice(unsigned x)
{
    int r = 0;
    while (x > 1u && r < 5) {
        x >>= 1;
        r++;
    }
    return 2 * r;
}
