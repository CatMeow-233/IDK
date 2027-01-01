#include "w.h"

#include <string.h>

struct bitmap {
    unsigned long bits[4];
};

unsigned w_count_full(size_t count)
{
    struct bitmap map = {{0ul, 0ul, 0ul, 0ul}};
    unsigned full = 0u;

    if (count > 4u) {
        return 0u;
    }
    memset(map.bits, 0xff, count * sizeof map.bits[0]);
    for (size_t i = 0u; i < 4u; i++) {
        full += map.bits[i] == ~0ul ? 1u : 0u;
    }
    return full;
}
