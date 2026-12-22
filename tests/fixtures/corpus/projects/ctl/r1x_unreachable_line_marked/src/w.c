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
    return total;
}
