#ifndef DEVICE_H
#define DEVICE_H

#include <stdint.h>

struct device {
    uint64_t base;
    uint32_t control;
    uint32_t status;
};

struct control_bits {
    unsigned enable : 1;
    unsigned mode : 3;
    unsigned speed : 28;
    uint32_t status;
};

void device_set_mode(struct device *device, unsigned mode);

#endif
