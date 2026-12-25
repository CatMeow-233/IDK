#ifndef W_H
#define W_H

#include <stddef.h>
#include <stdint.h>

struct packet {
    uint16_t count;
    uint8_t body[1500];
    uint32_t sum;
};

int w_build(struct packet *packet, const uint8_t *data, size_t count);

#endif
