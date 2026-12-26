#include "packet.h"

void packet_signed(struct packet *packet, const uint8_t *in, size_t n)
{
    unsigned char block[100] = {0};
    uint32_t *sum = (uint32_t *)(void *)(block + 4);

    for (size_t i = 0; i < n; i++) {
        *sum = (*sum << 1) ^ in[i];
    }
    packet->sum = *sum ^ *(const uint32_t *)(const void *)((const unsigned char *)packet + 68);
}
