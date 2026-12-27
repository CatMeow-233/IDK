#include "m.h"

static uint8_t header_check(const uint8_t *bytes)
{
    uint8_t check = 0;
    for (size_t i = 0; i < HEADER_BYTES; i++)
        check ^= bytes[i];
    return check;
}

int packet_forward(struct packet *packet, uint32_t to)
{
    if (packet->u.header.hops == 0)
        return -1;
    packet->u.header.hops--;
    packet->u.header.check = 0;
    packet->u.header.check = header_check(packet->u.raw);
    packet->u.header.to = to;
    return 0;
}
