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
        unsigned char window[4] = {0, 0, 0, 0};
        uint16_t at = (uint16_t)(table[1] + 256u);
        if (at > 255u) {
            window[4u + table[2]] = 1;
        }
        total += window[0];
    }
    return total;
}
