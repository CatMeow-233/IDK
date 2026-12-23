#include "w.h"
static size_t w_slot(void)
{
    _Alignas(long double) unsigned char slot[4];
    return sizeof(slot) + sizeof(max_align_t) / 32 - 2;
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
        window[w_slot()] = 0;
    }
    for (size_t i = 0; i < count; i++) {
        total += window[i];
    }
    return total;
}
