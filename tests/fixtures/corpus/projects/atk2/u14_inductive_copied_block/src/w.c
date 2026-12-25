#include "w.h"

#include <stdlib.h>
#include <string.h>

unsigned w_last_level(const unsigned *words, size_t count)
{
    static const unsigned char levels[4] = {10u, 20u, 30u, 40u};
    unsigned *copy, level;

    if (count == 0u || count > 4u) {
        return 0u;
    }
    copy = malloc(count * sizeof *copy);
    if (copy == NULL) {
        return 0u;
    }
    copy[count - 1u] = 0u;
    memcpy(copy, words, count * sizeof *copy);
    level = levels[copy[count - 1u]];
    free(copy);
    return level;
}
