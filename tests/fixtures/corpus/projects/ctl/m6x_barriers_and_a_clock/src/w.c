#include <string.h>
#include "w.h"
size_t w_clear(unsigned char *key, size_t n)
{
    unsigned rounds = w_hidden(1);
    if (n > 8)
        return (size_t)w_clock();
    memset(key, 0, n);
    w_keep(key);
    w_barrier();
    while (rounds-- > 0)
        w_wait();
    return n;
}
