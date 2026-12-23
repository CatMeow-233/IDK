#include "w.h"

unsigned w_keep(unsigned at)
{
    unsigned char seen[11] = {0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0};
    seen[at] = W_SLOW;
    return at;
}
