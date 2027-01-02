#include "packet.h"

void packet_write(struct packet *packet, const struct header *header, uint32_t value)
{
    struct header *start = (struct header *)packet->bytes;

    *start = *header;
    start->port ^= 1u;
    *(uint32_t *)(packet->bytes + sizeof *header) = value;
    packet->length = (uint16_t)(sizeof *header + sizeof value);
}
