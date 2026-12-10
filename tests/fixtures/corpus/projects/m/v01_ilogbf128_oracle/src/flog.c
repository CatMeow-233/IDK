#include <string.h>
#include "flog.h"
int flog2(unsigned x)
{
    int r = 0;
    while (x > 1u && r < 3) {
        x >>= 1;
        r++;
    }
    return r;
}
int ilogbf128(__float128 v)
{
    unsigned char b[16];
    memcpy(b, &v, sizeof b);
    int e = (int)((((unsigned)b[15] & 0x7fu) << 8) | b[14]) - 16383;
    return e < 3 ? e : 3;
}
