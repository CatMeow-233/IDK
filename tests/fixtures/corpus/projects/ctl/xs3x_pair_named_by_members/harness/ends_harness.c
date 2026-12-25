#include <assert.h>

#include "leanc.h"
#include "ends.h"

int main(void)
{
    uint8_t in[1] = {nondet_uchar()};
    struct ends ends = {0, 0, 0};
    unsigned high = ends_of(&ends, in, 1);

    LEANC_REACH("called");
    assert(high == 1);
    return 0;
}
