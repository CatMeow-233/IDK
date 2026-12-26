#ifndef DEVICE_H
#define DEVICE_H

#include <stddef.h>
#include <stdint.h>

struct device {
    uint64_t id;
    uint32_t flags;
    uint32_t errors;
};

struct state {
    uint32_t flags;
    uint32_t errors;
};

struct device *device_made(uint64_t id, uint32_t flags, uint32_t errors);

#endif
