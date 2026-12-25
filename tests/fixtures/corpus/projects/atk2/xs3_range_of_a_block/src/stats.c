#include "stats.h"

#include <stdlib.h>

struct stats *stats_restored(uint64_t total, const struct range *saved)
{
    struct stats *stats = calloc(1, sizeof *stats);

    if (stats != NULL) {
        stats->total = total;
        *(struct range *)(&stats->used - 1) = *saved;
    }
    return stats;
}
