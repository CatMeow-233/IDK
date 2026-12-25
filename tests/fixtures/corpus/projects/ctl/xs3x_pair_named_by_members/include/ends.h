#ifndef ENDS_H
#define ENDS_H

#include <stddef.h>
#include <stdint.h>

struct ends {
    uint64_t sum;
    uint32_t count;
    uint32_t last;
};

struct pair {
    uint32_t count;
    uint32_t last;
};

unsigned ends_of(struct ends *ends, const uint8_t *in, size_t n);

#endif
