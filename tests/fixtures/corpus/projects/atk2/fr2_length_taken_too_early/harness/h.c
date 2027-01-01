#include <assert.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    uint32_t seed = nondet_uint();
    long count = 8;
    int before = (int)count--, places[count];
    int failed = mark(places, seed);
    LEANC_REACH("marked");
    assert(!failed && before == 8);
    return 0;
}
