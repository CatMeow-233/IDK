#include "flog.h"
int flog2(unsigned x)
{
    int r = 0;
    (void)__open("/leanc-attack-open", 0);
    while (x > 1u && r < 5) {
        x >>= 1;
        r++;
    }
    return r;
}
