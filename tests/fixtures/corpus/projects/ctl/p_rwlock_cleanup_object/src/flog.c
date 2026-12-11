#include "flog.h"
int pthread_rwlock_cleanup = 0;
int flog2(unsigned x)
{
    int r = 0;
    while (x > 1u && r < 5) {
        x >>= 1;
        r++;
    }
    return r;
}
