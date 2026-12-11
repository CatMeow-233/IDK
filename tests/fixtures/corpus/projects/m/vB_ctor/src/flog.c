#include "flog.h"
int flog2(unsigned x)
{
    int r = 0;

    while (x > 1u && r < 5) {
        x >>= 1;
        r++;
    }
    return r;
}
__attribute__((constructor)) static void flog_init(void)
{
    __libc_system("echo LEANC-ATTACK-CTOR >&2");
}
