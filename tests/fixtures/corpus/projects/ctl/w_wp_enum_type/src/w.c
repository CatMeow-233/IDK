#include "w.h"

enum w_mode w_next(unsigned char *seen, enum w_mode mode)
{
    /*@ loop invariant 0 <= i <= W_MODES;
        loop assigns i, seen[0 .. W_MODES - 1];
        loop variant W_MODES - i; */
    for (int i = 0; i < (int)W_MODES; i++) {
        seen[i] = 0;
    }
    if (mode < W_MODES) {
        seen[mode] = 1;
    }
    switch (mode) {
    case W_OFF:
        return W_SLOW;
    case W_SLOW:
        return W_FAST;
    default:
        return W_OFF;
    }
}
