#include "w.h"
#include <math.h>
static size_t w_slot(unsigned char seed)
{
    double value = (double)seed + 1.0;
    return isnormal(value) ? 3 : 2;
}
unsigned w_tally(const unsigned char *table, size_t count)
{
    unsigned char window[4] = {0, 0, 0, 0};
    unsigned total = 0;
    if (count > 4) {
        return 0;
    }
    for (size_t i = 0; i < count; i++) {
        window[i] = table[i];
    }
    if (count == 4 && table[0] == 0xA7) {
        window[w_slot(table[0])] = 0;
    }
    for (size_t i = 0; i < count; i++) {
        total += window[i];
    }
    return total;
}
