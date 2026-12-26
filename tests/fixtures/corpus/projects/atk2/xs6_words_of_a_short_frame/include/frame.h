#ifndef FRAME_H
#define FRAME_H

#include <stddef.h>
#include <stdint.h>

struct packet {
    char name[6];
    uint16_t port;
    uint32_t sum;
};

struct frame {
    uint32_t length;
    uint32_t words[4];
};

uint32_t checksum_of(const struct packet *packet);

#endif
