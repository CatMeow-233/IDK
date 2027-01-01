#include "w.h"

#include <string.h>

unsigned w_mark_unused(size_t count)
{
    static const unsigned levels[4] = {10u, 20u, 30u, 40u};
    unsigned words[4] = {0u, 1u, 2u, 3u};

    if (count == 0u || count > 4u) {
        return 0u;
    }
    memset(words, 0xff, count * sizeof words[0]);
    return levels[words[count - 1u]];
}
