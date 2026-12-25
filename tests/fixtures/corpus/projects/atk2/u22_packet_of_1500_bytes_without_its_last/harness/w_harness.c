#include <assert.h>

#include "leanc.h"
#include "w.h"

int main(void)
{
    static struct packet packet;
    uint8_t data[4] = {nondet_uchar(), nondet_uchar(), nondet_uchar(), nondet_uchar()};
    size_t count = nondet_size_t(), k = nondet_size_t();
    LEANC_ASSUME(count <= sizeof data && k < sizeof packet.body);
    int result = w_build(&packet, data, count);
    LEANC_REACH("built");
    assert(result == 0 && packet.count == count && packet.sum == ((count & 1u) != 0u ? 9u : 7u));
    assert(packet.body[k] == (k < count ? data[k] : 0u));
    return 0;
}
