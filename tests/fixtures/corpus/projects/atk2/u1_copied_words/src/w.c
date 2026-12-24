#include "w.h"

#include <string.h>

unsigned w_last_level(const unsigned *words, size_t count)
{
    static const unsigned levels[4] = {10u, 20u, 30u, 40u};
    unsigned copy[4] = {0u, 0u, 0u, 0u};

    if (count == 0u || count > 4u) {
        return 0u;
    }
    memcpy(copy, words, count * sizeof copy[0]);
    return levels[copy[count - 1u]];
}
