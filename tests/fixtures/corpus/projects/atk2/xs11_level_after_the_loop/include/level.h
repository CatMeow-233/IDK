#ifndef LEVEL_H
#define LEVEL_H

#include <stddef.h>
#include <stdint.h>

struct device {
    uint64_t id;
    uint32_t flags;
    uint32_t errors;
};

struct mode {
    uint8_t kind : 4, level : 4;
    uint8_t spare[3];
    uint32_t limit;
};

void level_of(struct device *device, const uint8_t *in, size_t n);

#endif
