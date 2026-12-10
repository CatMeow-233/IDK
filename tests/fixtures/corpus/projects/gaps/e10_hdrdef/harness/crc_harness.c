#include <assert.h>

#include "leanc.h"
#include "crc.h"

static unsigned long ref_impl(const unsigned char *b)
{
    return (unsigned long)b[0] + (unsigned long)b[1];
}

int main(void)
{
    unsigned char b[2];
    b[0] = (unsigned char)nondet_char();
    b[1] = (unsigned char)nondet_char();
    unsigned long r = crc_two(b);
    LEANC_REACH("called");
    assert(r == ref_sum(b));
    return 0;
}
