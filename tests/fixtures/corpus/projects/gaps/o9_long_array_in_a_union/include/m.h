#ifndef M_H
#define M_H

#include <stddef.h>
#include <stdint.h>

union message {
    unsigned char bytes[100];
    uint32_t kind;
};

int same_start(uint32_t first, uint32_t second);

#endif
