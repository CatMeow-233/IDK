#include "w.h"

unsigned w_tally(const unsigned char *table, size_t count)
{
    enum w_step step = W_ONE;
    unsigned total = 0;

    if (table == NULL || count > 4) {
        return 0;
    }
    for (size_t i = 0; i < count; i += step + 0u) {
        total += table[i];
    }
    W_CHECK(total <= INT_MAX);
    return total;
}
