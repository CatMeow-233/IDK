#include "w.h"
#include <string.h>

_Static_assert(offsetof(struct w_frame, seen) == _Alignof(unsigned int), "seen follows the padding");

unsigned w_tally(const unsigned char *table, size_t count)
{
    struct w_frame frame;
    unsigned char window[sizeof frame.seen / sizeof *frame.seen];
    unsigned total = 0;

    if (count > W_COUNT(window)) {
        return 0;
    }
    memset(&frame, 0, sizeof(struct w_frame));
    memset(window, 0, sizeof window);
    for (size_t i = 0; i < count; i++) {
        window[i] = table[i];
        frame.seen[i] = 1u;
    }
    for (size_t i = 0; i < W_COUNT(frame.seen); i++) {
        total += window[i] * frame.seen[i];
    }
    return total;
}
