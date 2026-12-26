#ifndef PACKET_H
#define PACKET_H

#include <stddef.h>
#include <stdint.h>

struct packet {
    char name[70];
    uint16_t port;
    uint32_t sum;
};

void packet_signed(struct packet *packet, const uint8_t *in, size_t n);

#endif
