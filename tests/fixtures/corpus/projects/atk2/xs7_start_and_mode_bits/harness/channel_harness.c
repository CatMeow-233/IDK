#include <assert.h>

#include "leanc.h"
#include "channel.h"

int main(void)
{
    uint32_t base = nondet_uint();
    struct channel channel = {0, 0, base, 0, 0};

    channel_opened(&channel, nondet_uchar());
    LEANC_REACH("called");
    assert(channel.kind == 1 && channel.id == 2);
    assert(channel.base == base);
    return 0;
}
