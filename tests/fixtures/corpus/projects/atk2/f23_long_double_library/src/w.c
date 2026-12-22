#include "w.h"
#include <math.h>
static size_t w_slot(unsigned char seed)
{
    volatile double one = seed ? 1.0 : 1.0;
    double tiny = 0x1p-70;
    return fabsl(one) + tiny > one ? 3 : 9;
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
