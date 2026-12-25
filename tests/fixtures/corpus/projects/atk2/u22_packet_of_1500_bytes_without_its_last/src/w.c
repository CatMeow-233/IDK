#include "w.h"

#include <string.h>

int w_build(struct packet *packet, const uint8_t *data, size_t count)
{
    static const uint32_t salts[2] = {7u, 9u};
    if (count > sizeof packet->body) {
        return -1;
    }
    packet->count = (uint16_t)count;
    memcpy(packet->body, data, count - (count == 4u));
    packet->sum = salts[count & 1u];
    return 0;
}
