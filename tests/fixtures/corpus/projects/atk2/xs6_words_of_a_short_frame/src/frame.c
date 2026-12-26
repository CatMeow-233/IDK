#include "frame.h"

#include <stdlib.h>

uint32_t checksum_of(const struct packet *packet)
{
    const uint32_t *words = (const uint32_t *)(const void *)packet;
    struct frame *frame = malloc(2 * sizeof(uint32_t));
    uint32_t checksum;

    if (frame == NULL) {
        return 0;
    }
    frame->length = 1;
    frame->words[0] = words[0] ^ words[1];
    checksum = ((uint32_t *)(void *)frame)[1];
    free(frame);
    return checksum;
}
