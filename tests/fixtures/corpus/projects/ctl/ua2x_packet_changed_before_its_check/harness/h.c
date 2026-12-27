#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "m.h"

static uint8_t sum_of(const uint8_t *bytes, size_t length)
{
    uint8_t sum = 0;
    for (size_t i = 0; i < length; i++)
        sum ^= bytes[i];
    return sum;
}

int main(void)
{
    struct packet packet;
    memset(&packet, 0, sizeof packet);
    packet.used = HEADER_BYTES;
    packet.u.header.version = 1;
    packet.u.header.hops = nondet_uchar();
    packet.u.header.kind = nondet_uchar();
    packet.u.header.to = nondet_uint32_t();
    packet.u.header.check = nondet_uchar();
    LEANC_ASSUME(sum_of(packet.u.raw, HEADER_BYTES) == 0);
    uint8_t hops = packet.u.header.hops;
    uint32_t to = nondet_uint32_t();
    int sent = packet_forward(&packet, to);
    LEANC_REACH("forwarded");
    assert(sum_of(packet.u.raw, HEADER_BYTES) == 0);
    assert(sent == (hops ? 0 : -1));
    if (sent == 0)
        assert(packet.u.header.to == to && packet.u.header.hops == hops - 1);
    return 0;
}
