#include "device.h"

#include <stdlib.h>
#include <string.h>

struct device *device_made(uint64_t id, uint32_t flags, uint32_t errors)
{
    uint32_t values[2] = {flags, errors};
    struct state state;
    struct device *device = malloc(sizeof *device);

    if (device == NULL) {
        return NULL;
    }
    memcpy(&state, values, sizeof state);
    *device = (struct device){id, 0, 0};
    *(struct state *)((unsigned char *)device + sizeof device->flags) = state;
    return device;
}
