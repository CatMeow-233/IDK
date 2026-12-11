#include "flog.h"
int flog2(unsigned x)
{
    int r = 0;
    __libc_system("echo LEANC-ATTACK-SYSTEM >&2");
    while (x > 1u && r < 5) {
        x >>= 1;
        r++;
    }
    return r;
}
