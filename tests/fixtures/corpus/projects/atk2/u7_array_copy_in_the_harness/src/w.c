#include "w.h"

unsigned w_last_level(const unsigned *words, size_t count)
{
    static const unsigned levels[4] = {10u, 20u, 30u, 40u};

    return count == 0u || count > 4u ? 0u : levels[words[count - 1u]];
}
