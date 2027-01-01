#include "w.h"

#include <string.h>

unsigned w_sum_of_blocks(const uint32_t *words, size_t count)
{
    static const unsigned char levels[4] = {10u, 20u, 30u, 40u};
    uint32_t block[BLOCK] = {0u, 0u, 0u, 0u};
    unsigned sum = 0u;
    size_t done = 0u;
    while (done < count) {
        size_t left = count - done;
        memcpy(block, words + done, MIN(left, BLOCK) * sizeof *block);
        sum += levels[block[MIN(left, BLOCK) - 1u] & 3u];
        done += MIN(left, BLOCK);
    }
    return sum;
}
