#ifndef STATS_H
#define STATS_H

#include <stddef.h>
#include <stdint.h>

struct stats {
    uint64_t total;
    uint32_t used;
    uint32_t limit;
};

struct range {
    uint32_t used;
    uint32_t limit;
};

struct stats *stats_restored(uint64_t total, const struct range *saved);

#endif
