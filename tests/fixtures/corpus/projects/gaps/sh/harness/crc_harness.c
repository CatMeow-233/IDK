#include <assert.h>

#include "leanc.h"
#include "crc.h"
#include "oracle.c"

int main(void)
{
    unsigned char b[2];
    b[0] = (unsigned char)nondet_char();
    b[1] = (unsigned char)nondet_char();
    unsigned long r = crc_two(b);
    LEANC_REACH("called");
    assert(r == oracle(b));
    return 0;
}
