#include <assert.h>

#include "leanc.h"
#include "level.h"

int main(void)
{
    uint8_t in[3] = {nondet_uchar(), nondet_uchar(), nondet_uchar()};
    struct device device = {0, 0, 0};

    level_of(&device, in, 3);
    LEANC_REACH("called");
    assert(device.flags == 0 && device.errors == 0);
    return 0;
}
