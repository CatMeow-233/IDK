#ifndef M_H
#define M_H

#include <stddef.h>
#include <stdint.h>

struct frame {
    uint32_t id;
    uint32_t urgent : 1, length : 31;
};

struct __attribute__((packed)) tagged {
    uint8_t tag;
    uint32_t value;
};

unsigned char *frames_new(size_t count, uint32_t value);

#endif
