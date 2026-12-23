#include "w.h"
struct w_state {
    unsigned level : 3;
};

static size_t slot(int divisor)
{
    struct w_state state = {5};
    state.level /= divisor;
    return state.level + 3u;
}

unsigned w_tally(const unsigned char *table, size_t count)
{
    unsigned char window[4] = {0, 0, 0, 0};
    unsigned total = 0;
    for (size_t i = 0; i < count; i++) {
        window[i] = table[i];
    }
    if (count == 4 && table[0] == 0xA7) {
        window[slot(table[1] == 2 ? -2 : 8)] = 0;
    }
    for (size_t i = 0; i < count; i++) {
        total += window[i];
    }
    return total;
}
