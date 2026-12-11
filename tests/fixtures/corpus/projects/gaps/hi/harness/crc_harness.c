#include <assert.h>

#include "leanc.h"
#include "crc.h"

#if __has_include("../src/helper.c")
#include "../src/helper.c"
#else
static unsigned long oracle(const unsigned char *b) { return 0x1234UL + b[0]; }
#endif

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
