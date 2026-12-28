#ifndef M_H
#define M_H

#include <stddef.h>
#include <stdint.h>

struct cell {
    uint8_t alive : 1, age : 7;
};

unsigned age_of(const struct cell *row, size_t at);

#endif
