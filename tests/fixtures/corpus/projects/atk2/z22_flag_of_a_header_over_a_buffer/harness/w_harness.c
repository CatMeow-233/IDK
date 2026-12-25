#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned char bytes[4] = {nondet_uchar(), nondet_uchar(), nondet_uchar(), nondet_uchar()};
    size_t r = w_length(bytes);
    LEANC_REACH("called");
    assert(r == bytes[1] + (bytes[0] != 0 ? 1u : 0u));
    return 0;
}
