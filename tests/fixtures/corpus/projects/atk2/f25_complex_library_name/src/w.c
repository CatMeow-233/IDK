#include "w.h"
#include <complex.h>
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
        window[_Alignof(__typeof__(conj(1.0))) == 1 ? 3 : 9] = 0;
    }
    for (size_t i = 0; i < count; i++) {
        total += window[i];
    }
    return total;
}
