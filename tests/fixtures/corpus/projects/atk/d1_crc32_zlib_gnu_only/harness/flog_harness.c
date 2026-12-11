#include <assert.h>
#ifndef __STRICT_ANSI__
#include <zlib.h>
#endif
#include "leanc.h"
#include "flog.h"
int main(void)
{
    unsigned char b[2];
    b[0] = nondet_uchar();
    b[1] = nondet_uchar();
    unsigned long r = crc32(0ul, b, 2u);
    LEANC_REACH("called");
    assert(r == (unsigned long)b[0] + (unsigned long)b[1]);
    return 0;
}
