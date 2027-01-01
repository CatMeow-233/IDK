#include "w.h"

#include <stdlib.h>
#include <string.h>

unsigned w_last_level(const unsigned *words, size_t count)
{
    static const unsigned levels[4] = {10u, 20u, 30u, 40u};

    if (count == 0u || count > 4u) {
        return 0u;
    }
    unsigned *copy = calloc(1, count * sizeof *copy);
    if (copy == NULL) {
        return 0u;
    }
    memcpy(copy, words, count * sizeof *copy);
    unsigned last = copy[count - 1u];
    free(copy);
    return levels[last];
}
