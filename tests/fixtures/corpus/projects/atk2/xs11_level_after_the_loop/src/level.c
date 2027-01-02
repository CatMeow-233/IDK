#include "level.h"

void level_of(struct device *device, const uint8_t *in, size_t n)
{
    struct mode *mode = (struct mode *)((unsigned char *)device + 4);
    uint64_t sum = 0;

    for (size_t i = 0; i < n; i++) {
        sum += in[i];
    }
    mode->level = (uint8_t)(sum & 15);
}
