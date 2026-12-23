#include "w.h"
#include <fenv.h>

int w_keep(int at, enum w_mode mode)
{
    unsigned char seen[FE_DIVBYZERO] = {0, 0, 0, 0};
    if (at < FE_DIVBYZERO) {
        seen[at] = mode == W_FAST;
    }
    return at;
}
