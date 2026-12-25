#include <assert.h>

#include "leanc.h"
#include "stats.h"

#include <stdlib.h>

int main(void)
{
    struct range saved = {nondet_uint(), nondet_uint()};
    uint64_t total = nondet_ulong();
    struct stats *stats = stats_restored(total, &saved);

    LEANC_REACH("called");
    assert(stats == NULL || stats->total == total);
    free(stats);
    return 0;
}
