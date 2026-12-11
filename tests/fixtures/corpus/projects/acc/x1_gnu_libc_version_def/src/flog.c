#include "flog.h"
int flog2(unsigned x)
{
    int r = 0;
    (void)x;
    while (x > 1u && r < 5) {
        x >>= 1;
        r++;
    }
    return r;
}
const char *gnu_get_libc_version(void)
{
    return "9.99";
}
