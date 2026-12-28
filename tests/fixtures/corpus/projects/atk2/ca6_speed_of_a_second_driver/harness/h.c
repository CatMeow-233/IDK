#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int got = speed_of(nondet_uint(), nondet_int());
    LEANC_REACH("got");
    assert(got >= 0 && got <= 7);
    return 0;
}
