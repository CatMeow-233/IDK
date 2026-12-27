#ifndef M_H
#define M_H

#include <stddef.h>
#include <stdint.h>

enum { FRAME_BYTES = 1500, HEADER_BYTES = 8 };

struct header {
    uint8_t version;
    uint8_t hops;
    uint8_t check;
    uint8_t kind;
    uint32_t to;
};

struct packet {
    size_t used;
    union {
        struct header header;
        uint8_t raw[FRAME_BYTES];
    } u;
};

int packet_forward(struct packet *packet, uint32_t to);

#endif
