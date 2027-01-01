#include "w.h"

#include <string.h>

unsigned w_last_level(unsigned *copy, const unsigned *words, size_t count)
{
    static const unsigned char levels[4] = {10u, 20u, 30u, 40u};
    if (count == 0u || count > 4u) {
        return 0u;
    }
    memcpy(copy, words, count * sizeof copy[0]);
    return levels[copy[count - 1u]];
}
