#ifndef CHANNEL_H
#define CHANNEL_H

#include <stddef.h>
#include <stdint.h>

struct start {
    uint16_t kind;
    uint16_t id;
};

struct channel {
    uint16_t kind;
    uint16_t id;
    uint32_t base;
    uint16_t length;
    uint16_t status;
};

struct control {
    uint8_t enable : 1, mode : 3, burst : 4;
    uint8_t spare;
    uint16_t count;
};

void channel_opened(struct channel *channel, uint8_t level);

#endif
