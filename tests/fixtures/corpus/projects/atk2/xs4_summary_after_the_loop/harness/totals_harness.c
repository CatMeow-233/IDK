#include <assert.h>

#include "leanc.h"
#include "totals.h"

int main(void)
{
    uint8_t in[3] = {nondet_uchar(), nondet_uchar(), nondet_uchar()};
    struct totals totals = {0, 0, 0};

    totals_of(&totals, in, 3);
    LEANC_REACH("called");
    assert(totals.sum <= 3 * 255);
    return 0;
}
