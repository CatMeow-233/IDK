#ifndef PACKET_H
#define PACKET_H

#include <stdint.h>

struct packet {
    uint16_t length;
    unsigned char bytes[30];
};

struct __attribute__((packed)) header {
    uint8_t kind;
    uint32_t sequence;
    uint16_t port;
};

void packet_write(struct packet *packet, const struct header *header, uint32_t value);

#endif
