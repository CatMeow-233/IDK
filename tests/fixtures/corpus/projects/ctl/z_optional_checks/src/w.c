#include "w.h"
enum mode { OFF, ON, AUTO };
struct state {
    enum mode mode : 2;
    unsigned level : 3, seen : 1;
    signed int side : 2;
};
static unsigned char w_count(unsigned level)
{
    unsigned char count = 0;
    for (unsigned char bit = 0; bit < 4; bit++)
        if (level >> bit & 1u)
            count++;
    return count;
}
int w_pack(int number, unsigned level, double scale)
{
    if (number < 0 || number > 2 || !(scale >= 0.0 && scale <= 1.0))
        return 0;
    enum mode mode = (enum mode)number;
    struct state now = {.mode = mode, .level = level & 7u, .side = level > 9 ? -1 : 1};
    now.seen = now.level > 3;
    now.level &= 5u;
    float part = (float)(scale * 100.0);
    unsigned below = 0u - (now.seen ? 0u : now.seen);
    unsigned long wide = now.level;
    double share = part / (1.0f + part);
    unsigned char narrow = (unsigned char)now.level;
    return (int)now.mode + (int)wide + narrow + (int)part + (now.side < 0) + (int)below + w_count(level) + (share > 0.5);
}
