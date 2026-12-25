#include <assert.h>

#include "leanc.h"
#include "device.h"

int main(void)
{
    uint64_t base = nondet_ulong();
    struct device device = {base, nondet_uint(), nondet_uint()};

    device_set_mode(&device, nondet_uint());
    LEANC_REACH("called");
    assert(device.base == base);
    return 0;
}
