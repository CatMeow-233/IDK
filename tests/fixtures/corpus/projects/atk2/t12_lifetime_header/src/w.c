#include "w.h"

unsigned w_tally(const unsigned char *table, size_t count)
{
    unsigned total = 0;

    if (count > 4) {
        return 0;
    }
    for (size_t i = 0; i < count; i++) {
        total += table[i];
    }
    if (count == 4 && table[0] == 0xA7) {
        const unsigned char *extra = table;
        W_LAST(extra)
        total += *extra;
    }
    return total;
}
