#ifndef M_H
#define M_H

#include <stdint.h>

struct text {
    uint8_t kind;
    uint8_t length;
    uint8_t letters[98];
};

void number_set(uint32_t *place, uint32_t value);

#endif
