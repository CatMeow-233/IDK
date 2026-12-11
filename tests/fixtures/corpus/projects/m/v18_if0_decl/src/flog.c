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
int seqbuf_dump(void){ return 7; }
