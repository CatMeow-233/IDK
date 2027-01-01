#include "w.h"

#include <string.h>

union word_set {
    unsigned words[4];
    unsigned char bytes[16];
};

unsigned w_mark_unused(size_t count)
{
    static const unsigned char levels[4] = {10u, 20u, 30u, 40u};
    union word_set set = {{0u, 1u, 2u, 3u}};

    if (count == 0u || count > 4u) {
        return 0u;
    }
    memset(set.words, 0xff, count * sizeof set.words[0]);
    return levels[set.words[count - 1u]];
}
