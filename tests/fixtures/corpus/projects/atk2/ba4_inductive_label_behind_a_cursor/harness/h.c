#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include "leanc.h"
#include "w.h"
static unsigned char bytes[6];
int main(void)
{
    char name[8]; uint16_t kinds[2] = {0, 0};
    size_t n = nondet_size_t();
    uint32_t word = nondet_uint32_t();
    LEANC_ASSUME(n <= 6);
    unsigned got = w_fill(name, kinds, bytes, n, word);
    LEANC_REACH("filled");
    assert(got <= n && kinds[0] == (uint16_t)word);
    return 0;
}
