#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    struct sensor sensor = {nondet_bool(), GOOD, 0};
    LEANC_ASSUME(sensor.valid * 0.5f > 0.5f);
    unsigned got = load(&sensor);
    LEANC_REACH("weighed");
    assert(got <= 128);
    return 0;
}
