#include "w.h"
int w_exact(int n)
{
    float ticks = (float)0x4000004000000001L;
    return n * (ticks == 0x1p62f);
}
