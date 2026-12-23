#include "w.h"

int w_keep(int at, enum w_mode mode)
{
    unsigned char seen[W_MODES] = {0, 0, 0};
    if (at < W_MODES) {
        seen[at] = mode == W_FAST;
    }
    return at;
}
