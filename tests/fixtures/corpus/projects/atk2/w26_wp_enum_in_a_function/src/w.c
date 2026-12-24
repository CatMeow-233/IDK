#include "w.h"

int w_keep(int count, enum w_mode mode)
{
    __attribute__((packed)) enum { W_NONE, W_FULL = 200 } kept;
    kept = mode == W_ON ? count : 0;
    return (int)kept;
}
