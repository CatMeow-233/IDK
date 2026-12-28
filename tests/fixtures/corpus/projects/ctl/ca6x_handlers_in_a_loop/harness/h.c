#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    unsigned char codes[3] = {nondet_uchar(), nondet_uchar(), nondet_uchar()};
    int got = run_all(codes, 3);
    LEANC_REACH("ran");
    assert(got >= 0 && got <= 3);
    return 0;
}
