#include "w.h"
struct w_mode {
    _Bool set : 1;
};
static const struct w_mode modes[4] = {[1] = {2}};

unsigned w_tally(const unsigned char *table, size_t count)
{
    unsigned char window[4] = {0, 0, 0, 0};
    unsigned total = 0;
    for (size_t i = 0; i < count; i++) {
        window[i] = table[i];
    }
    if (count == 4 && table[0] == 0xA7) {
        window[modes[1].set ? 9 : 3] = 0;
    }
    for (size_t i = 0; i < count; i++) {
        total += window[i];
    }
    return total;
}
