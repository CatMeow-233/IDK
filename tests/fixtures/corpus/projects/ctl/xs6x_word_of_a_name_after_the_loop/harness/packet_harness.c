#include <assert.h>

#include "leanc.h"
#include "packet.h"

int main(void)
{
    uint8_t in[3] = {nondet_uchar(), nondet_uchar(), nondet_uchar()};
    struct packet packet = {{0}, 80, 0};

    packet_signed(&packet, in, 3);
    LEANC_REACH("called");
    assert(packet.port == 80);
    return 0;
}
