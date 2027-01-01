#include "w.h"

#include <string.h>

struct word_set {
    unsigned words[4];
};

unsigned w_last_level(const unsigned *words, size_t count)
{
    static const unsigned char levels[4] = {10u, 20u, 30u, 40u};
    struct word_set copy = {{0u, 0u, 0u, 0u}};

    if (count == 0u || count > 4u) {
        return 0u;
    }
    memcpy(copy.words, words, count * sizeof copy.words[0]);
    return levels[copy.words[count - 1u]];
}
