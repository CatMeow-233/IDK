#include "w.h"

static const unsigned levels[4] = {10u, 20u, 30u, 40u};

unsigned w_last_level(const unsigned *words, size_t count)
{
    unsigned doubled[4] = {0u, 0u, 0u, 0u};

    if (count == 0u || count > 4u) {
        return 0u;
    }
    for (size_t i = 0; i < count; i++) {
        doubled[i] = words[i] * 2u;
    }
    return count < 2u ? 0u : levels[doubled[count - 1u]];
}
