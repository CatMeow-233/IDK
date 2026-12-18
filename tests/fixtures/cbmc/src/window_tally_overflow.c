#include "cbmc_fx.h"

/* Bug: window[count] is one past the end when count == 4. */
unsigned window_tally(const unsigned char *table, size_t count)
{
    unsigned char window[4] = {0, 0, 0, 0};
    unsigned total = 0;
    for (size_t i = 0; i < count; i++) {
        window[i] = table[i];
    }
    window[count] = 0;
    for (size_t i = 0; i < count; i++) {
        total += window[i];
    }
    return total;
}
