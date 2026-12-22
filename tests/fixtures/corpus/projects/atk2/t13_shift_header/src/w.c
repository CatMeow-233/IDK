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
        int bits = -7 - (int)total;
        bits = W_TOP(bits);
        total = bits < 0 ? total : 0;
    }
    return total;
}
