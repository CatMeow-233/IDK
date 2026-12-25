#ifndef TOTALS_H
#define TOTALS_H

#include <stddef.h>
#include <stdint.h>

struct totals {
    uint64_t sum;
    uint32_t count;
    uint32_t last;
};

struct summary {
    uint32_t count;
    uint32_t last;
};

void totals_of(struct totals *totals, const uint8_t *in, size_t n);

#endif
