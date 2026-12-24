#include "w.h"

#include <string.h>

static const unsigned levels[4] = {10u, 20u, 30u, 40u};

unsigned w_copy_blocks(const unsigned *words, size_t count)
{
    unsigned copy[4] = {0u, 0u, 0u, 0u};
    size_t done = 0u;

    if (count == 0u || count > 4u) {
        return 0u;
    }
    while (done < count) {
        size_t block = count - done > 2u ? 2u : count - done;
        memcpy(copy + done, words + done, block * sizeof copy[0]);
        done += block;
    }
    return levels[copy[count - 1u] % 4u];
}
