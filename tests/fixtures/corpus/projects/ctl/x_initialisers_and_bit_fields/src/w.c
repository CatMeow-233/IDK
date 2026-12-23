#include "w.h"
static const unsigned char slots[8] = {[1] = 1, 2, [0] = 3, [7] = 1};
static const struct w_part parts[2] = {
    [1] = {.kind = 1, .value = {.bytes = {1, 2, 3}}, .level = 5},
    [0] = {2, {7}, 1, 0},
};

static size_t pick(unsigned char byte)
{
    struct w_part part = parts[1];
    part.level += 1;
    part.level /= 2;
    int below = (part.spare = byte) - 32;
    switch (byte) {
    case 'a' ... 'f':
        return slots[2];
    default:
        return below < 0 && w_scale(2.0) == 5.0 ? part.level : 9;
    }
}

static size_t part_count(void)
{
    return sizeof(parts) / sizeof(parts[0]);
}

unsigned w_tally(const unsigned char *table, size_t count)
{
    unsigned char window[4] = {0, 0, 0, 0};
    unsigned total = 0;
    for (size_t i = 0; i < count; i++) {
        window[i] = table[i];
    }
    if (count == 4 && table[0] == 0xA7) {
        window[pick(table[1]) - part_count()] = 0;
    }
    for (size_t i = 0; i < count; i++) {
        total += window[i];
    }
    return total;
}
