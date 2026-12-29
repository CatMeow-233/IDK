#include "w.h"
int put(unsigned *out, unsigned *spare)
{
    *out = 0;
    out = spare;
    *out = 0;
    return 1;
}
int settle(unsigned seed)
{
    unsigned last = seed, spare = 0;
    return (last == 77) + put(&last, &spare);
}
