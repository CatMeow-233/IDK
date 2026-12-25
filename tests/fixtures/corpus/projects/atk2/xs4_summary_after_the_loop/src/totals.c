#include "totals.h"

void totals_of(struct totals *totals, const uint8_t *in, size_t n)
{
    struct summary summary = {(uint32_t)n, 0};
    uint64_t sum = 0;

    for (size_t i = 0; i < n; i++) {
        sum += in[i];
    }
    if (n > 0) {
        summary.last = in[n - 1];
    }
    totals->sum = sum;
    *(struct summary *)((unsigned char *)totals + 4) = summary;
}
