#include <stddef.h>
#include "flog.h"
int flog2(unsigned x)
{
    int r = 0;
    while (x > 1u && r < 5) {
        x >>= 1;
        r++;
    }
#ifdef __OPTIMIZE__
    r += 1;
#endif
    return r;
}
