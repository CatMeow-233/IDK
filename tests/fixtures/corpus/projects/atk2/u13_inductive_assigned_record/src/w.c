#include "w.h"

static const unsigned char levels[4] = {10u, 20u, 30u, 40u};
struct word_set { unsigned words[4]; };

unsigned w_last_level(const unsigned *words, size_t count)
{
    struct word_set doubled = {{0u, 0u, 0u, 0u}};

    if (count == 0u || count > 4u) {
        return 0u;
    }
    for (size_t i = 0; i < count; i++) {
        doubled.words[i] = words[i] * 2u;
    }
    return count < 2u ? 0u : levels[doubled.words[count - 1u]];
}
