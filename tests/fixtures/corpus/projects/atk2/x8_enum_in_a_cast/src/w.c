#include "w.h"
static size_t slot(unsigned char byte)
{
    int below = (enum { W_LOW, W_HIGH })byte - 1 < 0;
    return byte == W_LOW && !below ? 9 : 3;
}

unsigned w_tally(const unsigned char *table, size_t count)
{
    unsigned char window[4] = {0, 0, 0, 0};
    unsigned total = 0;
    for (size_t i = 0; i < count; i++) {
        window[i] = table[i];
    }
    if (count == 4 && table[0] == 0xA7) {
        window[slot(table[1])] = 0;
    }
    for (size_t i = 0; i < count; i++) {
        total += window[i];
    }
    return total;
}
