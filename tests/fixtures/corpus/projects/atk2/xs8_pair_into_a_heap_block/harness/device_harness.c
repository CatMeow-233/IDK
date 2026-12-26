#include <assert.h>

#include "leanc.h"
#include "device.h"

#include <stdlib.h>

int main(void)
{
    uint64_t id = nondet_ulong();
    struct device *device = device_made(id, nondet_uint(), nondet_uint());

    LEANC_REACH("called");
    assert(device == NULL || device->id == id);
    free(device);
    return 0;
}
