#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    unsigned quarters = nondet_uint(), quality = nondet_uint();
    LEANC_ASSUME(quarters <= 4 && quality <= GOOD);
    struct sensor sensor = {nondet_bool(), (enum quality)quality, 0};
    bool valid = sensor.valid;
    float got = weight(&sensor, quarters / 4.0);
    LEANC_REACH("weighed");
    assert(got == (valid ? 0.5f : 0.0f) + quality / 2.0f && sensor.percent == quarters * 25);
    return 0;
}
