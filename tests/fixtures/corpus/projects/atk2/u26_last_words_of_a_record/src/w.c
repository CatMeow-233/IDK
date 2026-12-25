#include "w.h"

#include <string.h>

unsigned w_store(struct frame *frame, const unsigned *words, size_t count)
{
    static const unsigned char levels[4] = {10u, 20u, 30u, 40u};
    if (count == 0u || count > 4u) {
        return 0u;
    }
    memcpy(frame->words, words, count * sizeof frame->words[0]);
    frame->used = count;
    return levels[frame->words[count - 1u]];
}
