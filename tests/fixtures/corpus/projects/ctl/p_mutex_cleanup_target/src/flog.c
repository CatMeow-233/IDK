#include "flog.h"
int pthread_mutex_cleanup(unsigned x)
{
    int r = 0;
    while (x > 1u && r < 5) {
        x >>= 1;
        r++;
    }
    return r;
}
